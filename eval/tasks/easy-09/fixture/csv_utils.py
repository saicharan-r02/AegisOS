

def split_csv_line(line: str) -> list[str]:
    return [col.strip() for col in line.split(",")]
