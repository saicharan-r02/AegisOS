from typing import Any


def paginate(items: list[Any], page: int, page_size: int) -> list[Any]:
    start = page * page_size
    end = start + page_size
    return items[start:end]
