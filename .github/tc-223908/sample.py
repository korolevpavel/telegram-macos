from live import one

sessions = {
    "picker": ["--open", "chat.screen", "--peer", "7770002"],
    "broadcast": ["--open", "chat.screen", "--peer", "8597704792"],
}
checks = {
    "picker": ("composer", "emoji", "stickers", "recent-tab", "two-saved", "first-menu",
               "one-saved", "second-menu", "none-saved"),
    "broadcast": ("channel-loaded", "read-only"),
}
first, second = "5_8830001", "5_8830002"
markers = ("glass.pill", "bar.pill", "title|title", "history", "history.rows", "tap.entertainments",
           "tabs", "sections", "page.emoji", "page.stickers", "page.gifs", "grid", "tab.recent",
           "tab.trending", "row." + first, first, "row." + second, second, "menu.0", "restriction", "searchEmpty")


def enabled(row):
    return row and row.get("tappable") is True and not row.get("disabled")


def button(row, role="button"):
    return enabled(row) and row.get("role") == role


def title(rows, expected):
    header = one(rows, "glass.pill") or one(rows, "bar.pill")
    text = one(rows, "title|title")
    return header and (expected in header.get("label", "") or text and text.get("text") == expected)


def triggers(rows):
    return [row for row in rows if row.get("id", "").endswith("tap.entertainments") and enabled(row)]


def broadcast(rows):
    return title(rows, "Lab Channel") and one(rows, "history") and any(
        item.get("id", "").startswith("m") and item["id"][1:].isdigit()
        or item.get("text") == "Results are in: every sample passed" for item in rows
    )


def tab(rows, page):
    pane = one(rows, "page." + page)
    if not pane:
        return False
    tabs = one([row for row in rows if row["page"] == pane["page"]], "tabs")
    return tabs and not tabs.get("disabled")


def saved(rows, expected):
    ids = {row.get("id") for row in rows}
    if not tab(rows, "gifs") or {"restriction", "searchEmpty", "menu.0"} & ids:
        return False
    trending = one(rows, "tab.trending")
    if not button(trending) or ("tab.recent" in ids) != bool(expected):
        return False
    if ids & {first, second} != set(expected):
        return False
    if ids & {"row." + first, "row." + second} != ({"row." + expected[0]} if expected else set()):
        return False
    page = [row for row in rows if row["page"] == trending["page"]]
    return one(page, "grid") and all(button(one(page, name)) for name in expected)


def remove(rows):
    action = one(rows, "menu.0")
    return button(action, "menuItem") and action.get("label") == "Remove GIF"


def check(name, live):
    if name == "broadcast":
        live.wait("channel-loaded", broadcast, timeout=40)
        live.wait("read-only", lambda rows: broadcast(rows) and not triggers(rows) and not any(
            row.get("id") in (first, second, "menu.0", "page.gifs") for row in rows
        ))
        return
    rows = live.wait("composer", lambda rows: title(rows, "Alice Cooper") and len(triggers(rows)) == 1, timeout=40)
    live.press(triggers(rows)[0])
    live.wait("emoji", lambda rows: tab(rows, "emoji"))
    live.key("tab")
    live.wait("stickers", lambda rows: tab(rows, "stickers"))
    live.key("tab")
    rows = live.wait("recent-tab", lambda rows: tab(rows, "gifs") and button(one(rows, "tab.recent")))
    live.press(one(rows, "tab.recent"))
    rows = live.wait("two-saved", lambda rows: saved(rows, (first, second)))
    live.menu(one(rows, first))
    rows = live.wait("first-menu", remove)
    live.press(one(rows, "menu.0"))
    rows = live.wait("one-saved", lambda rows: saved(rows, (second,)))
    live.menu(one(rows, second))
    rows = live.wait("second-menu", remove)
    live.press(one(rows, "menu.0"))
    live.wait("none-saved", lambda rows: saved(rows, ()))
