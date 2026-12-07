import math


def paginate_items(items, page=1, per_page=9):
    """
    Slice a list of items into pages and return pagination metadata.
    """
    try:
        current_page = max(1, int(page or 1))
    except (ValueError, TypeError):
        current_page = 1

    per_page = max(1, int(per_page or 9))
    total_items = len(items)
    total_pages = max(1, math.ceil(total_items / per_page))
    if current_page > total_pages:
        current_page = total_pages

    start = (current_page - 1) * per_page
    end = start + per_page

    return {
        "items": items[start:end],
        "page": current_page,
        "per_page": per_page,
        "total_items": total_items,
        "total_pages": total_pages,
        "has_prev": current_page > 1,
        "has_next": current_page < total_pages,
        "prev_page": current_page - 1,
        "next_page": current_page + 1,
    }
