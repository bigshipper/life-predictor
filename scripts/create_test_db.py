"""Generate a synthetic iMessage chat.db for testing.

Creates 5 contacts with 500 messages total, with known response patterns.
"""

import random
import sqlite3
import sys
from pathlib import Path

OUTPUT = Path(__file__).parent.parent / "tests" / "fixtures" / "chat.db"

CONTACTS = [
    (1, "+14025551001", "Alice"),
    (2, "+14025551002", "Bob"),
    (3, "+14025551003", "Carol"),
    (4, "+14025551004", "Dave"),
    (5, "+14025551005", "Eve"),
]

# Chat identifiers for DM chats
CHATS = [
    (c[0], f"iMessage;-;{c[1]}", 45, None)  # style=45 = DM
    for c in CONTACTS
]

# Group chat
CHATS.append((6, "chat123456", 43, "Test Group"))

SAMPLE_TEXTS = [
    "Hey, how's it going?",
    "Not bad, you?",
    "Pretty good!",
    "Want to grab lunch?",
    "Sure, where?",
    "The usual place",
    "Sounds good, see you at noon",
    "Running a bit late",
    "No worries",
    "Just arrived",
    "On my way",
    "Thanks!",
    "lol",
    "haha nice",
    "That's awesome",
    "Did you see that?",
    "Yeah totally",
    "Let me check",
    "Ok sounds good",
    "Talk later?",
]

# Apple epoch offset (2001-01-01)
APPLE_EPOCH = 978307200
# Base timestamp: 2024-01-01 in Apple nanoseconds
BASE_TS = (1704067200 - APPLE_EPOCH) * int(1e9)


def create_db():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    if OUTPUT.exists():
        OUTPUT.unlink()

    conn = sqlite3.connect(str(OUTPUT))
    cur = conn.cursor()

    # Create tables matching iMessage schema (simplified)
    cur.executescript("""
        CREATE TABLE handle (
            ROWID INTEGER PRIMARY KEY,
            id TEXT UNIQUE NOT NULL
        );

        CREATE TABLE chat (
            ROWID INTEGER PRIMARY KEY,
            chat_identifier TEXT,
            style INTEGER,
            display_name TEXT
        );

        CREATE TABLE message (
            ROWID INTEGER PRIMARY KEY,
            text TEXT,
            date INTEGER,
            is_from_me INTEGER DEFAULT 0,
            handle_id INTEGER,
            item_type INTEGER DEFAULT 0,
            associated_message_type INTEGER DEFAULT 0
        );

        CREATE TABLE chat_message_join (
            chat_id INTEGER,
            message_id INTEGER
        );
    """)

    # Insert handles
    for rowid, identifier, _name in CONTACTS:
        cur.execute("INSERT INTO handle (ROWID, id) VALUES (?, ?)", (rowid, identifier))

    # Insert chats
    for rowid, chat_id, style, display_name in CHATS:
        cur.execute(
            "INSERT INTO chat (ROWID, chat_identifier, style, display_name) VALUES (?, ?, ?, ?)",
            (rowid, chat_id, style, display_name),
        )

    random.seed(42)
    msg_rowid = 0
    ts = BASE_TS

    for _ in range(500):
        msg_rowid += 1
        # Pick a random contact
        contact_idx = random.randint(0, len(CONTACTS) - 1)
        handle_rowid = CONTACTS[contact_idx][0]
        chat_rowid = contact_idx + 1  # DM chat

        # 30% chance of group message
        if random.random() < 0.3:
            chat_rowid = 6  # group chat

        is_from_me = random.choice([0, 1])
        text = random.choice(SAMPLE_TEXTS)

        # Advance time by 1-3600 seconds (in nanoseconds)
        ts += random.randint(1, 3600) * int(1e9)

        cur.execute(
            "INSERT INTO message (ROWID, text, date, is_from_me, handle_id, item_type, associated_message_type) "
            "VALUES (?, ?, ?, ?, ?, 0, 0)",
            (msg_rowid, text, ts, is_from_me, handle_rowid),
        )
        cur.execute(
            "INSERT INTO chat_message_join (chat_id, message_id) VALUES (?, ?)",
            (chat_rowid, msg_rowid),
        )

    conn.commit()
    conn.close()
    print(f"Created test database at {OUTPUT} with {msg_rowid} messages")


if __name__ == "__main__":
    create_db()
