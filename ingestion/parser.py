
import re
import json
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = PROJECT_DIR / "raw" / "it_act.txt"
OUTPUT_FILE = PROJECT_DIR / "processed" / "it_act_1.json"

ACT_NAME = "Information Technology Act, 2000"

chapter_pattern = re.compile(
    r"^\s*CHAPTER\s+([IVXLCDM]+)\s*$",
    re.IGNORECASE
)

# Optional amendment marker, followed by numeric/alphanumeric section number.
section_pattern = re.compile(
    r"^\s*(?:\d+\[)?(\d{1,3}[A-Z]*)\.\s*(.+?)\s*$",
    re.IGNORECASE
)


def normalize(text):
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return text.split()


def extract_expected_sections(lines, start_index):

    expected = {}

    for line in lines[:start_index]:

        match = section_pattern.match(line)

        if not match:
            continue

        number = match.group(1).upper()
        title = match.group(2).strip()

        if re.search(r"\[\s*Omitted", line, re.IGNORECASE):
            continue

        expected[number] = title

    return expected


def is_real_section_heading(number, heading, expected):

    if number not in expected:
        return False

    # Must have some actual heading text.
    if not heading.strip():
        return False

    # The section number must be present in the Arrangement.
    # Do not compare title words because amendments can change titles.
    return True


def extract_title(line):

    match = section_pattern.match(line)

    if not match:
        return "Unknown"

    title = match.group(2)

    parts = re.split(r"\s*[—–-]\s*", title, maxsplit=1)

    return parts[0].strip().rstrip(".")


def section_sort_key(number):

    match = re.fullmatch(r"(\d+)([A-Z]*)", number)

    return int(match.group(1)), match.group(2)




def parse_act():

    raw_text = INPUT_FILE.read_text(
        encoding="utf-8",
        errors="replace"
    )

    # --------------------------------------------------
    # 1. Extract expected sections from Arrangement
    # --------------------------------------------------

    all_lines = raw_text.splitlines()

    start_index = next(
        (
            i for i, line in enumerate(all_lines)
            if "BE it enacted by Parliament" in line
        ),
        None
    )

    if start_index is None:
        raise ValueError("Could not find the beginning of the Act body.")

    expected = extract_expected_sections(
        all_lines,
        start_index
    )

    print("Expected sections:", len(expected))

    # --------------------------------------------------
    # 2. Extract the actual Act body
    # --------------------------------------------------

    body_text = raw_text.split(
        "BE it enacted by Parliament",
        1
    )[1]

    body_text = body_text.split(
        "STATEMENT OF OBJECTS AND REASONS",
        1
    )[0]

    # --------------------------------------------------
    # 3. Separate embedded section headings
    # --------------------------------------------------

    
    missing_sections = ["35", "81A"]

    section_numbers = "|".join(missing_sections)

    embedded_heading_pattern = re.compile(
        rf"(?<!\S)(?:\d+\[)?"
        rf"(?P<number>{section_numbers})\."
    )

    body_text = embedded_heading_pattern.sub(
        lambda match: "\n" + match.group(0),
        body_text
    )

    lines = body_text.splitlines()

    # --------------------------------------------------
    # 4. Section extraction
    # --------------------------------------------------

    records = []
    seen_sections = set()

    current_section = None
    current_chapter = None
    current_chapter_number = None

    def save_current_section():

        nonlocal current_section

        if current_section is None:
            return

        number = current_section["number"]

        text = "\n".join(current_section["lines"]).strip()

        if not text:
            current_section = None
            return

        number_match = re.fullmatch(r"(\d+)([A-Z]*)", number)

        section_id = (
            f"ITA2000_S{int(number_match.group(1)):03d}"
            f"{number_match.group(2)}"
        )

        records.append({
            "id": section_id,
            "act_name": ACT_NAME,
            "section_number": number,
            "section_title": current_section["title"],
            "chapter_name": current_section["chapter_name"],
            "jurisdiction": "India",
            "source_file": INPUT_FILE.name,
            "text": text
        })

        current_section = None

    for line in lines:

        stripped = line.strip()

        if stripped.upper().startswith(
            "STATEMENT OF OBJECTS AND REASONS"
        ):
            break

        chapter_match = chapter_pattern.match(line)

        if chapter_match:

            save_current_section()

            current_chapter_number = chapter_match.group(1).upper()
            current_chapter = None
            continue

        if current_chapter_number and current_chapter is None:

            if stripped and stripped.upper() != "SECTIONS":
                current_chapter = stripped

            continue

        section_match = section_pattern.match(line)

        if section_match:

            number = section_match.group(1).upper()
            heading = section_match.group(2)

            if re.search(
                r"\[\s*Omitted",
                heading,
                re.IGNORECASE
            ):
                save_current_section()
                continue

            if (
                number in expected
                and number not in seen_sections
                and is_real_section_heading(number, heading, expected)
            ):

                save_current_section()

                title = re.split(
                    r"\s*[.–—-]\s*",
                    heading,
                    maxsplit=1
                )[0].strip().rstrip(".")

                current_section = {
                    "number": number,
                    "title": title,
                    "chapter_name": current_chapter,
                    "lines": [line]
                }

                seen_sections.add(number)
                continue

        if current_section is not None:
            current_section["lines"].append(line)

    save_current_section()

    missing = sorted(
        set(expected) - seen_sections,
        key=section_sort_key
    )

    return records, missing



def main():

    records, missing = parse_act()

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(records, file, indent=4, ensure_ascii=False)

    print("\nParsing completed!")
    print("Sections extracted:", len(records))
    print("Unique section numbers:", len({
        r["section_number"] for r in records
    }))

    print("\nMissing sections:", missing)

    # Check duplicate IDs.
    ids = [r["id"] for r in records]

    if len(ids) != len(set(ids)):
        print("WARNING: Duplicate IDs found!")
    else:
        print("No duplicate IDs.")

    print("Output saved:", OUTPUT_FILE)


if __name__ == "__main__":
    main()
