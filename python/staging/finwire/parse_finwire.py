from pathlib import Path


FINWIRE_LAYOUTS = {
    "CMP": (
        (
            ("PTS", 15),
            ("RECTYPE", 3),
            ("COMPANYNAME", 60),
            ("CIK", 10),
            ("STATUS", 4),
            ("INDUSTRYID", 2),
            ("SPRATING", 4),
            ("FOUNDINGDATE", 8),
            ("ADDRLINE1", 80),
            ("ADDRLINE2", 80),
            ("POSTALCODE", 12),
            ("CITY", 25),
            ("STATEPROVINCE", 20),
            ("COUNTRY", 24),
            ("CEONAME", 46),
            ("DESCRIPTION", 150),
        ),
        (),
    ),
    "SEC": (
        (
            ("PTS", 15),
            ("RECTYPE", 3),
            ("SYMBOL", 15),
            ("ISSUETYPE", 6),
            ("STATUS", 4),
            ("NAME", 70),
            ("EXID", 6),
            ("SHOUT", 13),
            ("FIRSTTRADEDATE", 8),
            ("FIRSTTRADEEXCHG", 8),
            ("DIVIDEND", 12),
            ("CONAMEORCIK", 0),
        ),
        (10, 60),
    ),
    "FIN": (
        (
            ("PTS", 15),
            ("RECTYPE", 3),
            ("YEAR", 4),
            ("QUARTER", 1),
            ("QTRSTARTDATE", 8),
            ("POSTINGDATE", 8),
            ("REVENUE", 17),
            ("EARNINGS", 17),
            ("EPS", 12),
            ("DILUTEDEPS", 12),
            ("MARGIN", 12),
            ("INVENTORY", 17),
            ("ASSETS", 17),
            ("LIABILITIES", 17),
            ("SHOUT", 13),
            ("DILUTEDSHOUT", 13),
            ("CONAMEORCIK", 0),
        ),
        (10, 60),
    ),
}


def parse_finwire_record(record):
    """Split one fixed-width FINWIRE record without trimming source padding."""
    if len(record) < 18:
        raise ValueError(f"record is too short to identify a type: {len(record)} chars")

    record_type = record[15:18]
    if record_type not in FINWIRE_LAYOUTS:
        raise ValueError(f"unknown record type {record_type!r}")

    fields, variable_company_widths = FINWIRE_LAYOUTS[record_type]
    fixed_width = sum(width for _, width in fields)
    if variable_company_widths:
        company_width = len(record) - fixed_width
        if company_width not in variable_company_widths:
            expected = ", ".join(
                str(fixed_width + width) for width in variable_company_widths
            )
            raise ValueError(
                f"{record_type} record has {len(record)} chars; expected {expected}"
            )
        field_widths = [width if width else company_width for _, width in fields]
    else:
        if len(record) != fixed_width:
            raise ValueError(
                f"{record_type} record has {len(record)} chars; "
                f"expected {fixed_width}"
            )
        field_widths = [width for _, width in fields]

    values = []
    offset = 0
    for (field_name, _), width in zip(fields, field_widths):
        value = record[offset : offset + width]
        if len(value) != width:
            raise ValueError(f"incomplete {field_name} field")
        values.append(None if value == " " * width else value)
        offset += width

    return record_type, tuple(values)


def parse_finwire_file(file_path):
    """Yield (record type, parsed fields, original record) for a FINWIRE file."""
    file_path = Path(file_path)
    with file_path.open("r", encoding="utf-8", newline="") as source_file:
        for line_number, line in enumerate(source_file, start=1):
            record = line.rstrip("\r\n")
            try:
                record_type, values = parse_finwire_record(record)
            except ValueError as error:
                raise ValueError(f"{file_path}:{line_number}: {error}") from error
            yield record_type, values, record