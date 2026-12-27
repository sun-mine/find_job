"""Only server-side transitions create conversion labels."""

import json
import re
from uuid import uuid4
from ..core.database import get_db


RECEIPT = re.compile(r"[a-f0-9]{32}\.(?:[1-9]|10)")


def save(user, job, receipt):
    keys = (user, job["source"], job["source_job_id"])
    db = get_db()
    with db.cursor() as c:
        if c.execute(
            """INSERT INTO job_tracks (user_id,source,source_job_id,notes) VALUES (%s,%s,%s,'')
                ON DUPLICATE KEY UPDATE id=id""",
            keys,
        ):
            # A fast save may beat the browser visibility callback.
            if RECEIPT.fullmatch(receipt):
                rid, pos = receipt.split(".")
                c.execute(
                    """UPDATE rec_results SET seen_at=COALESCE(seen_at,NOW(6))
                    WHERE user_id=%s AND source=%s AND source_job_id=%s AND request_id=%s
                    AND pos=%s AND sent_at>=NOW()-INTERVAL 24 HOUR""",
                    (*keys, rid, int(pos)),
                )
            action(c, *keys, "saved")
    db.commit()


def issue(user, scene, model_id, rows, context):
    if not rows:
        return
    request_id = uuid4().hex
    payload = []
    for pos, row in enumerate(rows, 1):
        job = row["detail"]
        job["receipt"] = f"{request_id}.{pos}"
        payload.append(
            (
                request_id,
                pos,
                user,
                job["source"],
                job["source_job_id"],
                scene,
                model_id,
                json.dumps(row["features"]),
                json.dumps(context),
                json.dumps(row["tags"]),
            )
        )
    db = get_db()
    with db.cursor() as c:
        c.executemany(
            """INSERT INTO rec_results
            (request_id,pos,user_id,source,source_job_id,scene,model_id,features,context_tags,item_tags)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            payload,
        )
    db.commit()


def observe(user, receipt, click):
    rid, pos = receipt.split(".")
    db = get_db()
    with db.cursor() as c:
        c.execute(
            """UPDATE rec_results SET seen_at=COALESCE(seen_at,NOW(6)),
                 clicked_at=IF(%s,COALESCE(clicked_at,NOW(6)),clicked_at)
                 WHERE request_id=%s AND pos=%s AND user_id=%s
                 AND sent_at>=NOW()-INTERVAL 24 HOUR""",
            (click, rid, int(pos), user),
        )
    db.commit()


def action(cursor, user, source, key, name):
    # Last visible impression, never a request id supplied by the client.
    cursor.execute(
        """INSERT INTO rec_actions(user_id,source,source_job_id,action,request_id)
        VALUES (%s,%s,%s,%s,(SELECT request_id FROM rec_results
        WHERE user_id=%s AND source=%s AND source_job_id=%s
        AND seen_at>=NOW(6)-INTERVAL 7 DAY ORDER BY seen_at DESC LIMIT 1))""",
        (user, source, key, name, user, source, key),
    )
