
import re
import json
from pathlib import Path


# --------------------------------------------------
# 1. File paths and Act information
# --------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = PROJECT_DIR / "raw" / "competition_act.txt"
OUTPUT_FILE = PROJECT_DIR / "processed" / "competition_act.json"

ACT_NAME = "Competition Act, 2002"
ACT_PREFIX = "COMP2002"


# --------------------------------------------------
# 2. Regex patterns
# --------------------------------------------------

chapter_pattern = re.compile(
    r"^\s*CHAPTER\s+([IVXLCDM]+)\s*$",
    re.IGNORECASE
)

section_pattern = re.compile(
    r"^\s*(?:\d+\[)?(\d{1,3}[A-Z]*)\.\s*(.*?)\s*$",
    re.IGNORECASE
)


# --------------------------------------------------
# 3. Helper functions
# --------------------------------------------------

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

    return (
        number in expected
        and bool(heading.strip())
    )


def section_sort_key(number):

    match = re.fullmatch(r"(\d+)([A-Z]*)", number)

    return int(match.group(1)), match.group(2)


def extract_title(heading):

    title = re.split(
        r"\s*[.–—-]\s*",
        heading,
        maxsplit=1
    )[0]

    return title.strip().rstrip(".")


# --------------------------------------------------
# 4. Main parsing function
# --------------------------------------------------

def parse_act():

    raw_text = INPUT_FILE.read_text(
        encoding="utf-8",
        errors="replace"
    )

    all_lines = raw_text.splitlines()

    # --------------------------------------------------
    # A. Find the beginning of the Act body
    # --------------------------------------------------

    start_index = next(
        (
            i for i, line in enumerate(all_lines)
            if "BE it enacted by Parliament" in line
        ),
        None
    )

    if start_index is None:
        raise ValueError(
            "Could not find 'BE it enacted by Parliament'."
        )

    # --------------------------------------------------
    # B. Extract expected sections from Arrangement
    # --------------------------------------------------

    expected = extract_expected_sections(
        all_lines,
        start_index
    )

    print("Expected sections:", len(expected))

    # --------------------------------------------------
    # C. Extract actual Act body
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
    # D. Separate headings embedded in other lines
    # --------------------------------------------------

    # Find section numbers from the Arrangement.
    section_numbers = sorted(
        expected.keys(),
        key=len,
        reverse=True
    )

    if section_numbers:

        number_pattern = "|".join(
            re.escape(number)
            for number in section_numbers
        )

        # Some converted text files place section headings
        # after the previous section's text on the same line.
        embedded_heading_pattern = re.compile(
            rf"[ \t]{{2,}}(?=(?:\d+\[)?(?:{number_pattern})\.)"
        )

        body_text = embedded_heading_pattern.sub(
            "\n",
            body_text
        )

    lines = body_text.splitlines()

    # DEBUG: Inspect missing section headings

    missing_sections = [
        "53A", "53B", "53N", "53P",
        "53Q", "53T", "53U"
    ]

    for i, line in enumerate(lines):

        if re.search(
            r"53\s*[-–—]?\s*[ABNPQTU]\s*[.]",
            line,
            re.IGNORECASE
        ):
            print(f"\nLine {i + 1}: {repr(line)}")

            if i + 1 < len(lines):
                print("Next:", repr(lines[i + 1]))

    # --------------------------------------------------
    # E. Initialize extraction variables
    # --------------------------------------------------

    records = []
    seen_sections = set()

    current_section = None
    current_chapter = None
    current_chapter_number = None

    # --------------------------------------------------
    # F. Save the current section
    # --------------------------------------------------

    def save_current_section():

        nonlocal current_section

        if current_section is None:
            return

        number = current_section["number"]

        section_text = "\n".join(
            current_section["lines"]
        ).strip()

        if not section_text:
            current_section = None
            return

        number_match = re.fullmatch(
            r"(\d+)([A-Z]*)",
            number
        )

        section_id = (
            f"{ACT_PREFIX}_S{int(number_match.group(1)):03d}"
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
            "text": section_text
        })

        current_section = None

    # --------------------------------------------------
    # G. Process each line
    # --------------------------------------------------

    for line in lines:

        stripped = line.strip()

        # Stop at the end of the Act body.
        if stripped.upper().startswith(
            "STATEMENT OF OBJECTS AND REASONS"
        ):
            break

        # Detect chapter headings.
        chapter_match = chapter_pattern.match(line)

        if chapter_match:

            save_current_section()

            current_chapter_number = (
                chapter_match.group(1).upper()
            )

            current_chapter = None
            continue

        # Detect chapter names.
        if current_chapter_number and current_chapter is None:

            if stripped and stripped.upper() != "SECTIONS":
                current_chapter = stripped

            continue

        # Detect section headings.
        section_match = section_pattern.match(line)

        if section_match:

            number = section_match.group(1).upper()
            heading = section_match.group(2)

            # Ignore omitted sections.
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
                and is_real_section_heading(
                    number,
                    heading,
                    expected
                )
            ):

                save_current_section()

                current_section = {
                    "number": number,
                    "title": extract_title(heading),
                    "chapter_name": current_chapter,
                    "lines": [line]
                }

                seen_sections.add(number)
                continue

        # Append content to the current section.
        if current_section is not None:
            current_section["lines"].append(line)

    # Save the final section.
    save_current_section()

    # --------------------------------------------------
    # H. Find missing sections
    # --------------------------------------------------

    missing = sorted(
        set(expected) - seen_sections,
        key=section_sort_key
    )

    return records, missing


# --------------------------------------------------
# 5. Main function
# --------------------------------------------------

def main():

    records, missing = parse_act()

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            records,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\nParsing completed!")

    print("Sections extracted:", len(records))

    print(
        "Unique section numbers:",
        len({
            record["section_number"]
            for record in records
        })
    )

    print("\nMissing sections:", missing)

    # Check duplicate IDs.
    ids = [record["id"] for record in records]

    if len(ids) != len(set(ids)):
        print("WARNING: Duplicate IDs found!")
    else:
        print("No duplicate IDs.")

    print("\nOutput saved:", OUTPUT_FILE)


if __name__ == "__main__":
    main()
