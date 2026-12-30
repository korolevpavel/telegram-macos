import re
import time

from live import one

sessions = {key: [] for key in ("permissions", "sound", "archive", "message", "unmatched", "scroll")}


def peer(number):
    return f"cp{number}.{number}.-1"


alice = peer(7770002)
saved = peer(7770001)
channel_id = (2 << 32) + 7770200
channel = peer(channel_id)
message = f"message.{channel_id}.0.2"
archive = "g1"
markers = (alice, saved, channel, message, archive, "suspicious", "loading", "empty",
           "menu.0", "menu.1", "menu.2", "search-tabs", "header-search", "search-editor",
           "search-clear", "search-placeholder", "search-tab.-3", peer(7780000), peer(7780001))
plan = "r7770003_0_901_9301"
notes = "r7770003_0_902_9302"
markers += (plan, notes, "recentHeader", "primary", "secondary", "modal.title")
search_steps = ("main-list", "search-field", "search-focused", "cached-channel-post")
checks = {
    "downloads": ("main-list", "search-field", "downloads-tab", "both-downloads", "cancel-row", "cancel",
                  "cancel-prompt", "kept-both", "delete-row", "delete", "delete-prompt", "only-plan-left"),
    "permissions": ("main-list", "self-no-archive-or-mute-row", "self-no-archive-or-mute",
                    "self-closed", "broadcast-no-admin-row", "broadcast-no-admin"),
    "sound": ("main-list", "initial-chat-row", "initial-chat", "initial-times", "initial-checked",
              "initial-returned", "changed-chat-row", "changed-chat", "changed-times", "changed-checked",
              "changed-returned", "restored-chat-row", "restored-chat", "restored-times", "restored-checked"),
    "archive": ("main-list", "ordinary-menu-row", "ordinary-menu", "chat-moved-out-of-main", "archive-visible",
                "single-archived-chat", "archived-chat-menu-row", "archived-chat-menu", "archive-emptied",
                "archive-empty-or-closed", "chat-returned-to-main", "ordinary-menu-restored-row", "ordinary-menu-restored"),
    "message": search_steps + ("search-archive-row", "search-archive", "search-archive-closed",
                               "search-unarchive-row", "search-unarchive", "search-unarchive-closed",
                               "search-restored-row", "search-restored"),
    "unmatched": search_steps + ("cached-result-gone",),
    "scroll": ("long-list", "scrolled", "new-row-menu-row", "new-row-menu"),
}


def shown(rows, name):
    return any(row.get("id") == name for row in rows)


def menu_item(row):
    return row.get("role") == "menuItem" and re.fullmatch(r"menu\.[0-9]+", row.get("id", ""))


def clear(rows):
    return not any(menu_item(row) for row in rows)


def item(rows, label):
    choices = [row for row in rows if menu_item(row) and row.get("label") == label]
    return choices[0] if len(choices) == 1 else None


def menu_has(rows, labels, absent=()):
    return all(item(rows, label) for label in labels) and not any(
        menu_item(row) and row.get("label") in absent for row in rows)


def initial(rows):
    return (clear(rows) and all(one(rows, name) for name in (alice, channel, saved))
            and not any(shown(rows, name) for name in (archive, "suspicious")))


def menu(live, stage, target, labels, absent=()):
    rows = live.wait(stage + "-row", lambda rows: clear(rows) and one(rows, target))
    live.menu(one(rows, target))
    return live.wait(stage, lambda rows: menu_has(rows, labels, absent))


def permissions(live):
    menu(live, "self-no-archive-or-mute", saved, ("Pin", "Delete Chat"),
         ("Archive", "Unarchive", "Mute", "Unmute", "Leave Channel"))
    live.key("escape")
    live.wait("self-closed", initial)
    menu(live, "broadcast-no-admin", channel, ("Archive", "Leave Channel", "Mute"),
         ("Clear History", "Delete Chat", "Unarchive"))


def marked(rows, target):
    prefix = target["path"] + "."
    images = [row for row in rows if row["page"] == target["page"]
              and row["path"].startswith(prefix) and row["kind"] == "image"]
    return len(images) == 1 and images[0]["frame"][2:] == [9, 18]


def sound_menu(live, stage, expected):
    rows = menu(live, stage + "-chat", alice, ("Archive", "Mute", "Delete Chat"), ("Unmute", "Unarchive"))
    live.hover(item(rows, "Mute"))
    rows = live.wait(stage + "-times", lambda rows: menu_has(rows, ("Sound", "For 1 Hour", "Forever")))
    live.hover(item(rows, "Sound"), nested=True)

    def matches(rows):
        if not menu_has(rows, ("None", "Default")):
            return False
        page = item(rows, expected)["page"]
        return [row["label"] for row in rows if row["page"] == page and menu_item(row)
                and marked(rows, row)] == [expected]

    return live.wait(stage + "-checked", matches)


def sound(live):
    for stage, before, after in (("initial", "Default", "None"), ("changed", "None", "Default")):
        rows = sound_menu(live, stage, before)
        live.press(item(rows, after), nested=True)
        live.wait(stage + "-returned", initial)
    sound_menu(live, "restored", "Default")


def archive_chat(live):
    rows = menu(live, "ordinary-menu", alice, ("Archive", "Mute", "Delete Chat"), ("Unarchive",))
    live.press(item(rows, "Archive"))
    live.wait("chat-moved-out-of-main",
              lambda rows: clear(rows) and one(rows, archive) and one(rows, channel) and not shown(rows, alice))
    time.sleep(2.2)
    rows = live.wait("archive-visible", lambda rows: one(rows, archive) and not shown(rows, alice))
    live.press(one(rows, archive))
    live.wait("single-archived-chat", lambda rows: clear(rows) and one(rows, alice)
              and not any(shown(rows, name) for name in (channel, saved)))
    rows = menu(live, "archived-chat-menu", alice, ("Unarchive", "Mute", "Delete Chat"), ("Archive",))
    live.press(item(rows, "Unarchive"))
    live.wait("archive-emptied", lambda rows: clear(rows) and (initial(rows) or
              (one(rows, "empty") and not shown(rows, alice) and not shown(rows, channel))))
    time.sleep(2.2)
    rows = live.wait("archive-empty-or-closed", lambda rows: initial(rows) or one(rows, "empty"))
    if not initial(rows):
        live.key("escape")
    live.wait("chat-returned-to-main", initial)
    menu(live, "ordinary-menu-restored", alice, ("Archive", "Mute"), ("Unarchive",))


def search(live):
    rows = live.wait("search-field", lambda rows: initial(rows) and one(rows, "header-search")
                     and one(rows, "search-editor"))
    live.focus_search(rows)
    live.wait("search-focused", lambda rows: clear(rows) and one(rows, "search-editor")
              and (one(rows, "search-tabs") or one(rows, "search-clear"))
              and not any(shown(rows, name) for name in ("search-tab.-3", message)))
    live.type("sample passed")
    return live.wait("cached-channel-post", lambda rows: one(rows, message) and one(rows, "search-editor")
                     and not shown(rows, "search-placeholder") and not shown(rows, "search-tab.-3"))


def message_archive(live):
    search(live)
    for stage, action, inverse in (("search-archive", "Archive", "Unarchive"),
                                   ("search-unarchive", "Unarchive", "Archive"),
                                   ("search-restored", "Archive", "Unarchive")):
        rows = menu(live, stage, message, (action, "Leave Channel", "Mute"), (inverse, "Clear History"))
        if stage == "search-restored":
            return
        live.press(item(rows, action))
        live.wait(stage + "-closed", lambda rows: clear(rows) and one(rows, message))
        time.sleep(2.2)


def unmatched(live):
    found = search(live)
    page = one(found, message)["page"]
    live.type(" zzqnomatch")

    def no_matches(rows):
        status = one(rows, "loading") or one(rows, "empty")
        return (status and status["page"] == page and one(rows, "search-editor")
                and not shown(rows, "search-placeholder") and not shown(rows, message)
                and not any(row["page"] == page and row.get("id", "").startswith(
                    ("message.", "local.", "global.", "topic.", "recent.", "secret.")) for row in rows))

    time.sleep(1)
    rows = live.wait("cached-result-gone", no_matches)
    print("unmatched_state=" + ("offline-pending" if shown(rows, "loading") else "empty"), flush=True)


def long_rows(rows):
    return {row["id"] for row in rows if re.fullmatch(r"cp(7780[0-3][0-9][0-9])\.\1\.-1", row.get("id", ""))
            and one(rows, row["id"]) and not row.get("clippedBy")}


def scroll(live):
    rows = live.wait("long-list", lambda rows: clear(rows) and len(long_rows(rows)) >= 4, timeout=40)
    start = long_rows(rows)
    live.scroll(one(rows, sorted(start)[len(start) // 2]), -650)
    rows = live.wait("scrolled", lambda rows: len(long_rows(rows) - start) >= 3 and len(start - long_rows(rows)) >= 3)
    entered = sorted(long_rows(rows) - start)
    menu(live, "new-row-menu", entered[len(entered) // 2], ("Archive", "Mute", "Delete Chat"), ("Unarchive",))


def download_rows(rows, both):
    if not clear(rows) or not one(rows, "recentHeader") or any(shown(rows, key) for key in ("primary", "secondary", "modal.title")):
        return False
    expected = {plan: "Travel plan.txt"}
    if both:
        expected[notes] = "Lab notes.txt"
    page = one(rows, "recentHeader")["page"]
    entries = [row for row in rows if row["page"] == page and re.fullmatch(r"[dr][0-9_-]+", row.get("id", ""))]
    return len(entries) == len(expected) and all(one(entries, key) and one(entries, key).get("label") == label
                                                 for key, label in expected.items())


def delete_prompt(rows):
    def titled(button, title):
        return any(row["page"] == button["page"] and (row is button or row["path"].startswith(button["path"] + "."))
                   and title in (row.get("text"), row.get("label")) for row in rows)

    heading, delete, cancel = (one(rows, key) for key in ("modal.title", "primary", "secondary"))
    return (clear(rows) and heading and delete and cancel and delete["page"] == cancel["page"]
            and titled(heading, "Lab notes.txt") and titled(delete, "Delete") and titled(cancel, "Cancel"))


def downloads(live):
    rows = live.wait("search-field", lambda rows: initial(rows) and one(rows, "header-search") and one(rows, "search-editor"))
    live.focus_search(rows)
    rows = live.wait("downloads-tab", lambda rows: clear(rows) and one(rows, "search-editor") and one(rows, "search-tab.-3"))
    live.press(one(rows, "search-tab.-3"))
    live.wait("both-downloads", lambda rows: download_rows(rows, True))
    for stage, button, after in (("cancel", "secondary", "kept-both"), ("delete", "primary", "only-plan-left")):
        rows = menu(live, stage, notes, ("Delete",))
        live.press(item(rows, "Delete"))
        rows = live.wait(stage + "-prompt", delete_prompt)
        live.press(one(rows, button))
        live.wait(after, lambda rows: download_rows(rows, button == "secondary"))


def check(name, live):
    if name != "scroll":
        live.wait("main-list", initial, timeout=40)
    {"permissions": permissions, "sound": sound, "archive": archive_chat,
     "message": message_archive, "unmatched": unmatched, "scroll": scroll, "downloads": downloads}[name](live)
