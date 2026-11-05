import re
import json
from pathlib import Path

# --------------------------------------------------
# 1. File paths
# --------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = PROJECT_DIR / "raw" / "cleaned.txt"
OUTPUT_FILE = PROJECT_DIR / "processed" / "consumer_act.json"

ACT_NAME = "Consumer Protection Act, 2019"
TOTAL_SECTIONS = 107


# --------------------------------------------------
# 2. Patterns used to identify chapters and sections
# --------------------------------------------------

chapter_pattern = re.compile(
    r"^\s*CHAPTER\s+([IVXLCDM]+)\s*$",
    re.IGNORECASE
)

section_pattern = re.compile(
    r"^\s*(\d{1,3})\.\s+(.+?)\s*$"
)


# --------------------------------------------------
# 3. Extract the section title
# --------------------------------------------------

def extract_title(first_line):
    """
    Extracts the title from a section's opening line.

    Example:
    34. Jurisdiction of District Commission.—
    becomes:
    Jurisdiction of District Commission
    """

    match = section_pattern.match(first_line)

    if not match:
        return "Unknown"

    title_and_content = match.group(2)

    # Separate the title from the provision text.
    parts = re.split(r"\.\s*[—–-]\s*|[—–]\s*", title_and_content, maxsplit=1)

    return parts[0].strip().rstrip(".")


# --------------------------------------------------
# 4. Main parsing function
# --------------------------------------------------

def parse_act():

    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Input file not found: {INPUT_FILE}")

    raw_text = INPUT_FILE.read_text(encoding="utf-8", errors="replace")
    lines = raw_text.splitlines()

    # Find the beginning of the actual Act.
    # This avoids parsing the arrangement/list of sections.
    start_index = next(
        (
            i for i, line in enumerate(lines)
            if "BE it enacted by Parliament" in line
        ),
        None
    )

    if start_index is None:
        raise ValueError("Could not find the beginning of the Act.")

    lines = lines[start_index:]

    records = []

    current_section = None
    current_chapter = None
    current_chapter_number = None
    expected_section = 1

    def save_current_section():

        nonlocal current_section

        if current_section is None:
            return

        section_text = "\n".join(current_section["lines"]).strip()

        if not section_text:
            return

        record = {
            "id": f"CPA2019_S{current_section['number']:03d}",
            "act_name": ACT_NAME,
            "section_number": str(current_section["number"]),
            "section_title": current_section["title"],
            "chapter_name": current_section["chapter_name"],
            "jurisdiction": "India",
            "source_file": INPUT_FILE.name,
            "text": section_text
        }

        records.append(record)
        current_section = None

    # --------------------------------------------------
    # Process each line
    # --------------------------------------------------

    for line in lines:

        stripped = line.strip()

        # Stop before explanatory material after the Act.
        if stripped.upper().startswith("STATEMENT OF OBJECTS AND REASONS"):
            break

        # Detect chapter headings.
        chapter_match = chapter_pattern.match(line)

        if chapter_match:
            save_current_section()

            current_chapter_number = chapter_match.group(1).upper()
            current_chapter = None
            continue

        # Capture the chapter title from the next non-empty line.
        if current_chapter_number and current_chapter is None:
            if stripped and stripped.upper() != "SECTIONS":
                current_chapter = stripped
            continue

        # Detect the next expected section.
        section_match = section_pattern.match(line)

        if section_match:

            section_number = int(section_match.group(1))

            # Only accept sequential section numbers.
            # This helps avoid mistaking numbered footnotes for sections.
            if section_number == expected_section:

                save_current_section()

                current_section = {
                    "number": section_number,
                    "title": extract_title(line),
                    "chapter_name": current_chapter,
                    "lines": [line]
                }

                expected_section += 1
                continue

        # Add remaining lines to the current section.
        if current_section is not None:
            current_section["lines"].append(line)

    # Save the final section.
    save_current_section()

    return records


# --------------------------------------------------
# 5. Save extracted sections as JSON
# --------------------------------------------------

def main():

    records = parse_act()

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(records, file, indent=4, ensure_ascii=False)

    print("Parsing completed!")
    print(f"Sections extracted: {len(records)}")
    print(f"Output saved to: {OUTPUT_FILE}")

    # Basic validation
    extracted_numbers = {
        int(record["section_number"])
        for record in records
    }

    missing_sections = sorted(
        set(range(1, TOTAL_SECTIONS + 1)) - extracted_numbers
    )

    if missing_sections:
        print("WARNING: Missing sections:", missing_sections)
    else:
        print("All 107 section numbers were detected.")


if __name__ == "__main__":
    main()