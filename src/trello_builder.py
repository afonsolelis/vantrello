import os
import time
import json
import duckdb
import requests
from typing import List, Dict, Any
from .logger import get_logger

TRELLO_API = "https://api.trello.com/1"


class TrelloDuckBuilder:
    def __init__(self, trello_key: str, trello_token: str, snapshots_dir: str):
        self.key = trello_key
        self.token = trello_token
        self.snapshots_dir = snapshots_dir
        os.makedirs(snapshots_dir, exist_ok=True)
        self.logger = get_logger()
        self.logger.info(f"TrelloDuckBuilder inicializado - Snapshots: {snapshots_dir}")

    def _get(self, path: str, params: Dict[str, Any] = None):
        if params is None:
            params = {}
        p = {"key": self.key, "token": self.token}
        p.update(params)
        url = f"{TRELLO_API}/{path.lstrip('/')}"
        r = requests.get(url, params=p, timeout=30)
        r.raise_for_status()
        return r.json()

    def _create_schema(self, con: duckdb.DuckDBPyConnection):
        con.execute("CREATE TABLE IF NOT EXISTS snapshot_meta(key TEXT, value TEXT);")
        con.execute(
            """
            CREATE TABLE trello_boards(
                id TEXT,
                name TEXT,
                closed BOOLEAN,
                dateLastActivity TIMESTAMP,
                url TEXT,
                shortLink TEXT
            );
            """
        )
        con.execute(
            """
            CREATE TABLE trello_lists(
                id TEXT,
                boardId TEXT,
                name TEXT,
                pos DOUBLE,
                closed BOOLEAN
            );
            """
        )
        con.execute(
            """
            CREATE TABLE trello_cards(
                id TEXT,
                boardId TEXT,
                listId TEXT,
                name TEXT,
                description TEXT,
                closed BOOLEAN,
                due TIMESTAMP,
                start TIMESTAMP,
                dateLastActivity TIMESTAMP,
                url TEXT,
                shortLink TEXT
            );
            """
        )
        con.execute(
            """
            CREATE TABLE trello_members(
                id TEXT,
                username TEXT,
                fullName TEXT
            );
            """
        )
        con.execute(
            """
            CREATE TABLE trello_card_members(
                cardId TEXT,
                memberId TEXT
            );
            """
        )
        con.execute(
            """
            CREATE TABLE trello_actions(
                id TEXT,
                boardId TEXT,
                cardId TEXT,
                actionType TEXT,
                memberCreatorId TEXT,
                date TIMESTAMP,
                data_json JSON
            );
            """
        )

    def _insert(self, con: duckdb.DuckDBPyConnection, table: str, rows: List[Dict[str, Any]]):
        if not rows:
            return
        cols = list(rows[0].keys())
        placeholders = ",".join(["?"] * len(cols))
        sql = f"INSERT INTO {table} ({','.join(cols)}) VALUES ({placeholders})"
        values = [tuple(row.get(c) for c in cols) for row in rows]
        con.executemany(sql, values)

    def build(self) -> str:
        ts_us = str(time.time_ns() // 1000)
        duck_path = os.path.join(self.snapshots_dir, f"{ts_us}.duckdb")
        self.logger.info(f"Criando DuckDB direto do Trello: {duck_path}")

        con = duckdb.connect(duck_path)
        try:
            # Schema
            self._create_schema(con)
            con.execute("INSERT INTO snapshot_meta VALUES (?,?)", ["created_at_unix_us", ts_us])
            con.execute("INSERT INTO snapshot_meta VALUES (?,?)", ["source", "trello"])

            # Boards
            boards = self._get("members/me/boards", params={"fields": "name,closed,dateLastActivity,url,shortLink"})
            boards_rows = [
                {
                    "id": b.get("id"),
                    "name": b.get("name"),
                    "closed": b.get("closed"),
                    "dateLastActivity": b.get("dateLastActivity"),
                    "url": b.get("url"),
                    "shortLink": b.get("shortLink"),
                }
                for b in boards
            ]
            self._insert(con, "trello_boards", boards_rows)

            # For each board, lists, cards, members, actions
            for b in boards_rows:
                bid = b["id"]
                # Lists
                lists = self._get(f"boards/{bid}/lists", params={"fields": "name,pos,closed"})
                list_rows = [
                    {
                        "id": l.get("id"),
                        "boardId": bid,
                        "name": l.get("name"),
                        "pos": l.get("pos"),
                        "closed": l.get("closed"),
                    }
                    for l in lists
                ]
                self._insert(con, "trello_lists", list_rows)

                # Cards (with idMembers)
                cards = self._get(
                    f"boards/{bid}/cards",
                    params={
                        "fields": "name,desc,idList,closed,due,start,dateLastActivity,url,shortLink",
                        "members": "true",
                        "member_fields": "username,fullName",
                    },
                )
                card_rows = []
                cm_rows = []
                for c in cards:
                    card_rows.append(
                        {
                            "id": c.get("id"),
                            "boardId": bid,
                            "listId": c.get("idList"),
                            "name": c.get("name"),
                            "description": c.get("desc"),
                            "closed": c.get("closed"),
                            "due": c.get("due"),
                            "start": c.get("start"),
                            "dateLastActivity": c.get("dateLastActivity"),
                            "url": c.get("url"),
                            "shortLink": c.get("shortLink"),
                        }
                    )
                    for mid in c.get("idMembers", []) or []:
                        cm_rows.append({"cardId": c.get("id"), "memberId": mid})
                self._insert(con, "trello_cards", card_rows)
                self._insert(con, "trello_card_members", cm_rows)

                # Members
                members = self._get(f"boards/{bid}/members", params={"fields": "username,fullName"})
                mem_rows = [
                    {"id": m.get("id"), "username": m.get("username"), "fullName": m.get("fullName")}
                    for m in members
                ]
                self._insert(con, "trello_members", mem_rows)

                # Actions (limited snapshot for movements and creation)
                actions = self._get(
                    f"boards/{bid}/actions",
                    params={
                        "filter": "updateCard:idList,createCard,copyCard,moveCardToBoard,moveCardFromBoard,updateCard:closed",
                        "limit": 1000,
                        "fields": "type,date,data,idMemberCreator",
                    },
                )
                act_rows = []
                for a in actions:
                    data_json = json.dumps(a.get("data", {}))
                    card_id = None
                    d = a.get("data", {})
                    if isinstance(d, dict):
                        c = d.get("card")
                        if isinstance(c, dict):
                            card_id = c.get("id")
                    act_rows.append(
                        {
                            "id": a.get("id"),
                            "boardId": bid,
                            "cardId": card_id,
                            "actionType": a.get("type"),
                            "memberCreatorId": a.get("idMemberCreator"),
                            "date": a.get("date"),
                            "data_json": data_json,
                        }
                    )
                self._insert(con, "trello_actions", act_rows)

            self.logger.info("Snapshot Trello -> DuckDB concluído")
            return duck_path
        finally:
            con.close()
