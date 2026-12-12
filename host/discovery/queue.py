import contextlib
import difflib
import fcntl
import http.client
import json
import sqlite3
import time
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

from inference_graph import fingerprint

from . import local, depth
from .physics import (
    BRANCHES,
    FOLLOW,
    INSTRUCTION,
    SCOPE,
    UNITS,
    normalized,
    require,
    strict_json,
)
from .sources import freeze

TZ = ZoneInfo("Asia/Shanghai")

# An unanswered submission belongs to that candidate only. It cannot be sent
# by the ordinary reviewer again or supply a decision to a handoff.
REVIEW_READY = """COALESCE((SELECT event FROM events e WHERE e.id=j.id AND
    event IN ('codex_sent','codex_cleared') ORDER BY e.rowid DESC LIMIT 1),'') != 'codex_sent'"""


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False)


def today():
    return datetime.now(TZ).date().isoformat()


def connect(home):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(home / "queue.sqlite", timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("ATTACH ? AS trusted", (str(home / "reviews.sqlite"),))
    db.execute("ATTACH ? AS graph", (str(home / "research.sqlite"),))
    db.executescript("""
    CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY,paused INTEGER,next REAL);
    INSERT OR IGNORE INTO control VALUES(1,0,0);
    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,branch TEXT,evidence TEXT,parent TEXT,
        revision INTEGER,note TEXT,state TEXT,lease REAL DEFAULT 0,retry REAL DEFAULT 0,
        attempts INTEGER DEFAULT 0,payload TEXT,answer TEXT,reason TEXT);
    CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY,version INTEGER,parent TEXT,
        hash TEXT,body TEXT,semantic TEXT,checks TEXT,status TEXT,near TEXT);
    CREATE TABLE IF NOT EXISTS contrasts(job TEXT PRIMARY KEY,anchor TEXT,inputs TEXT,signature TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS axes(job TEXT PRIMARY KEY,field TEXT,idx INTEGER,signature TEXT);
    CREATE TABLE IF NOT EXISTS events(at REAL,day TEXT,id TEXT,event TEXT,detail TEXT);
    CREATE INDEX IF NOT EXISTS events_by_job ON events(id,event);
    CREATE INDEX IF NOT EXISTS events_by_kind ON events(event);
    CREATE INDEX IF NOT EXISTS events_by_day ON events(day);
    CREATE INDEX IF NOT EXISTS jobs_by_state ON jobs(state);
    CREATE TABLE IF NOT EXISTS failures(role TEXT,kind TEXT,first REAL,last REAL,count INTEGER,
        PRIMARY KEY(role,kind));
    CREATE TABLE IF NOT EXISTS version_holds(id TEXT PRIMARY KEY,reason TEXT);
    CREATE INDEX IF NOT EXISTS candidates_by_semantic ON candidates(semantic);
    CREATE TABLE IF NOT EXISTS trusted.reviews(id TEXT PRIMARY KEY,receipt TEXT,mac TEXT);
    CREATE TABLE IF NOT EXISTS trusted.handoffs(id TEXT PRIMARY KEY,body TEXT,mac TEXT,claimed REAL);
    CREATE TABLE IF NOT EXISTS graph.nodes(id TEXT PRIMARY KEY,record TEXT);
    CREATE TABLE IF NOT EXISTS graph.edges(source TEXT,target TEXT,PRIMARY KEY(source,target));
    """)
    return db


@contextlib.contextmanager
def atomic(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


@contextlib.contextmanager
def worker(home):
    with (home / "worker.lock").open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def event(db, key, name, detail=""):
    db.execute("INSERT INTO events VALUES(?,?,?,?,?)", (time.time(), today(), key, name, detail))


def enqueue(db, branch, evidence, note="", parent=None, revision=1):
    key = fingerprint([branch, evidence, parent, revision, note])[:20]
    cur = db.execute(
        "INSERT OR IGNORE INTO jobs(id,branch,evidence,parent,revision,note,state) "
        "VALUES(?,?,?,?,?,?,'queued')",
        (key, branch, evidence, parent, revision, note),
    )
    if cur.rowcount:
        event(db, key, "queued", note or BRANCHES[branch])
    return key


def pending_local(db):
    return [dict(r) for r in db.execute("""SELECT j.id,e.rowid AS send_event,e.detail AS digest,e.at,j.reason
        FROM jobs j LEFT JOIN events e ON e.rowid=(SELECT max(rowid) FROM events
        WHERE id=j.id AND event='sent') WHERE j.state='uncertain'""")]


def close_unanswered(db, key, send_event, reason):
    """After manual reconciliation, retain the attempt without retry or credit."""
    with atomic(db):
        row = next((r for r in pending_local(db) if r["id"] == key), None)
        require(row and send_event and row["send_event"] == send_event and reason.strip(), "本地发送事件或核对依据不符")
        packet = json.loads(db.execute("SELECT payload FROM jobs WHERE id=?", (key,)).fetchone()[0])
        require(fingerprint(packet["messages"]) == row["digest"] and packet["task"]["id"] == key,
                "原发送内容已变，保留待核对状态")
        end(db, key, "no_receipt", dump(dict(send_event=send_event, digest=row["digest"], reason=reason)))
        block_dependents(db)


def block_dependents(db):
    # Propagate the strongest restriction down both kinds of dependency in one
    # transaction. UNION also terminates if damaged input contains a cycle.
    states = [
        ("queued", "依赖隔离解除，派发前重新验签"),
        ("waiting_version", "依据版本待复核"),
        ("waiting_local", "本地依赖发送结果待核对"),
        ("blocked_dependency", "父任务或对照依据失效，保留输入待核对"),
    ]
    rows = db.execute("""WITH RECURSIVE pending AS (
        SELECT j.id,j.state,j.parent,c.anchor,CASE
          WHEN p.state IN ('cannot_evaluate','rolled_back','expired','duplicate','resource_stopped',
                           'no_receipt','none','blocked_dependency')
            OR a.state IN ('cannot_evaluate','rolled_back','expired','revise','invalid','duplicate',
                           'resource_stopped','no_receipt','none','blocked_dependency') THEN 3
          WHEN p.state='uncertain' OR a.state='uncertain' THEN 2
          WHEN j.parent IN (SELECT id FROM version_holds) OR c.anchor IN (SELECT id FROM version_holds) THEN 1
          ELSE 0 END AS restriction
        FROM jobs j LEFT JOIN jobs p ON p.id=j.parent
        LEFT JOIN contrasts c ON c.job=j.id LEFT JOIN jobs a ON a.id=c.anchor
        WHERE j.state IN ('queued','waiting_version','waiting_local')
    ), holds(id,restriction) AS (
        SELECT id,restriction FROM pending WHERE restriction>0
        UNION
        SELECT j.id,h.restriction FROM pending j JOIN holds h ON h.id=j.parent OR h.id=j.anchor
    )
    SELECT j.id,j.state,coalesce(max(h.restriction),0)
    FROM pending j LEFT JOIN holds h ON h.id=j.id GROUP BY j.id,j.state""").fetchall()
    for key, state, restriction in rows:
        target, reason = states[restriction]
        if state != target:
            end(db, key, target, reason)


def plan(db, src, *, dispatch_only=False):
    # Never reopen on unrelated atlas changes, prompt edits, or a clock tick.
    with atomic(db):
        for row in db.execute(
            "SELECT id FROM jobs WHERE evidence!=? AND state IN ('queued','waiting_local','waiting_version')",
            (src["evidence"],)
        ):
            end(db, row["id"], "expired", "输入已更新")
        for row in db.execute(
            "SELECT id FROM jobs WHERE evidence!=? AND state IN ('review','approve') AND NOT ?",
            (src["evidence"], dispatch_only)
        ):
            end(db, row["id"], "expired", "原式或前期证据变更")
        block_dependents(db)
        for branch in BRANCHES:
            enqueue(db, branch, src["evidence"])


def end(db, key, state, reason):
    db.execute("UPDATE jobs SET state=?,lease=0,reason=? WHERE id=?", (state, reason, key))
    event(db, key, state, reason)


def weight_sums(x):
    """Unnormalized integer sums for a fixed example, without the derivative or its sign."""
    photons = [n * k * q * d for n, k, q, d in zip(x["n"], x["k"], x["q"], x["D"])]
    result = {}
    for label, weights in (("survivors", x["n"]), ("photons", photons)):
        result[label] = {
            "sum_w": sum(weights),
            "sum_wE": sum(w * e for w, e in zip(weights, x["E"])),
            "sum_wk": sum(w * k for w, k in zip(weights, x["k"])),
            "sum_wEk": sum(w * e * k for w, e, k in zip(weights, x["E"], x["k"])),
        }
    return result


def claim(db, src, interval, only=None, ticket=None):
    # Rolling handoffs validate and lease the full signed selection in one transaction.
    with contextlib.nullcontext() if db.in_transaction else atomic(db):
        now = time.time()
        control = db.execute("SELECT * FROM control").fetchone()
        if control["paused"] or now < control["next"]:
            return
        if only is None and db.execute(f"SELECT count(*) FROM jobs j WHERE state='review' AND {REVIEW_READY}").fetchone()[0] >= 20:
            return
        row = db.execute(
            "SELECT * FROM jobs WHERE state='queued' AND retry<=? AND evidence=? "
            "AND (? IS NULL OR id=?) "
            "AND NOT EXISTS (SELECT 1 FROM jobs u WHERE u.state IN ('uncertain','waiting_local') AND "
            "(u.id=jobs.parent OR u.id=(SELECT anchor FROM contrasts WHERE job=jobs.id))) "
            "ORDER BY parent IS NULL, rowid LIMIT 1",
            (now, src["evidence"], only, only),
        ).fetchone()
        if not row:
            return
        key = row["id"]
        if ticket:
            taken = db.execute(
                "UPDATE trusted.handoffs SET claimed=? WHERE id=? AND claimed IS NULL", (now, ticket)
            )
            require(taken.rowcount == 1, "交接已领取或不存在")
            event(db, ticket, "handoff_claimed", key)
        memory = [
            dict(r)
            for r in db.execute(
                "SELECT branch,state,substr(reason,1,300) AS reason FROM jobs "
                "WHERE reason IS NOT NULL AND id NOT IN (SELECT id FROM version_holds) "
                "AND state NOT IN ('no_receipt','uncertain','waiting_local') ORDER BY rowid DESC LIMIT 8"
            )
        ]
        nodes = []
        for record, in db.execute("SELECT record FROM graph.nodes WHERE id NOT IN "
                                  "(SELECT 'derived-'||id FROM version_holds) ORDER BY rowid DESC LIMIT 4"):
            node = json.loads(record)
            if node["layer"] == "derived" and node["evidence"] == src["evidence"]:
                nodes.append(node["statement"])
        task = dict(
            **src,
            id=key,
            branch=row["branch"],
            problem=BRANCHES[row["branch"]],
            feedback=row["note"],
            scope=SCOPE,
            definitions=UNITS,
            memory=memory,
            conditional=nodes,
        )
        if row["parent"]:
            prev = db.execute("SELECT body,checks FROM candidates WHERE id=?", (row["parent"],)).fetchone()
            if prev:
                task["previous"] = [json.loads(s) for s in prev]
        if row["branch"] == "response" and row["parent"] and "previous" in task:
            parent = task["previous"][0]
            if task["previous"][1]["branch"] == "flat":
                task["fixed"] = {k: v for k, v in parent["example"].items() if k != "D"}
                task["problem"] += " 固定上轮见证的 E,k,n,q，仅改变 D。请严格保持 fixed 数组。"
        contrast = db.execute("SELECT anchor, inputs FROM contrasts WHERE job=?", (key,)).fetchone()
        if contrast:
            task["fixed"] = json.loads(contrast["inputs"])
            task["weight_sums"] = weight_sums(task["fixed"])
            task["problem"] = (
                "仅检验 fixed 给出的对照。用归一化商法则分别计算两斜率，明确同号、异号或零。"
                "weight_sums 是程序提供的 t=0 加权和，光子权重省略公共因子 1/10000。"
                "各态权重满足 w'_i=-k_i w_i。说明如何从这些和得到导数。"
            )
        if task.get("fixed"):
            task["problem"] += " 只检验给定条件下的实例，kind 限 opposite / not_opposite。"
        task["problem"] += f" 提交 candidate 时 question 必须填 {key}，禁止附加 reason 字段。"
        axis = db.execute("SELECT field,idx FROM axes WHERE job=?", (key,)).fetchone()
        system = INSTRUCTION
        if axis:
            task["axis"] = dict(field=axis[0], index=axis[1])
            task["require_baseline"] = True
            task["population_control"] = depth.control(task["fixed"], task["axis"])
            system = INSTRUCTION.replace("只给最后一个实例，derivation 限 180 字，写出商法则和最后两数即可", "derivation 限 3000 字，写清两组的商法则、分界推导及最小反例")
            task["problem"] = (
                f"question 必须填 {key}，candidate 禁止附加 reason 字段。kind 限 opposite 或 not_opposite。"
                "weight_sums 为原组基准点的加权和，光子权重省略公共因子 1/10000。"
                + depth.instruction(task) + depth.comparison_instruction(task)
            )
        task["generation"] = [local.THINKING, local.OUTPUT]
        recent = db.execute("SELECT detail FROM events WHERE event='tuning' ORDER BY rowid DESC LIMIT 1").fetchone()
        if recent:
            adjustment = json.loads(recent[0])
            task["feedback_check"] = adjustment["feedback"]
            task["review_metrics"] = {k: adjustment[k] for k in ("outcomes", "truncated", "quality")}
            if adjustment["truncated"]:
                task["generation"][1] = local.EXTENDED_OUTPUT
            if axis and adjustment["outcomes"]["reject"]:
                task["numerators"] = depth.numerator_reference(task["fixed"], task["branch"], task["axis"])
                task["problem"] += (
                    "程序提供未约分的商法则分子 ax²+bx+c 及二次判别式，光子权重省略公共因子。"
                    "请独立解释消项、端点、退化和必要条件。程序提供的计算不计为理论增量。"
                )
        # Bound the prompt conservatively by UTF-8 bytes, including room for chat framing.
        def fits():
            return len((system + dump(task)).encode()) + task["generation"][1] + 1024 <= local.CONTEXT
        while task["memory"] and not fits():
            task["memory"].pop()
        if not fits():
            task.pop("previous", None)
        if not fits():
            task["generation"][1] = local.OUTPUT
        while task["conditional"] and not fits():
            task["conditional"].pop()
        require(fits(), "冻结证据超过上下文，需缩小选题范围")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": dump(task)}]
        packet = dump(
            {"task": task, "messages": messages, "model": local.MODEL, "profile": local.profile(),
             "prompt": fingerprint(system)}
        )
        db.execute(
            "UPDATE jobs SET state='leased',lease=?,attempts=attempts+1,payload=? WHERE id=?",
            (now + local.TIMEOUT + 60, packet, key),
        )
        db.execute("UPDATE control SET next=?", (now + interval,))
        event(db, key, "leased", fingerprint(packet))
        return key, messages


def similar(db, c, *, after=0, through=2**63-1):
    def clean(t):
        return "".join(ch for ch in unicodedata.normalize("NFKC", t).casefold() if ch.isalnum())[:600]

    claim_text = clean(c["claim"])
    # Release each read lock before comparing text. Candidate rows are append-only.
    near = []
    while True:
        rows = db.execute("SELECT rowid,id,body FROM candidates WHERE rowid>? AND rowid<=? "
                          "ORDER BY rowid LIMIT 128", (after, through)).fetchall()
        for after, key, body in rows:
            other = clean(json.loads(body)["claim"])
            if claim_text == other:
                near.append(key)
                continue
            matcher = difflib.SequenceMatcher(None, claim_text, other)
            if matcher.real_quick_ratio() >= .78 and matcher.quick_ratio() >= .78 and matcher.ratio() >= .78:
                near.append(key)
        if len(rows) < 128:
            return near


def finish(db, key):
    # The response is already durable. Recheck ownership after off-lock verification.
    query = "SELECT * FROM jobs WHERE id=? AND state='received'"
    row = db.execute(query, (key,)).fetchone()
    require(row is not None, "回执归属冲突")
    invalid = None
    task = json.loads(row["payload"])["task"]
    try:
        answer = json.loads(row["answer"])
        require(answer["finish"] == "stop", "响应截断")
        c = strict_json(answer["content"])
        depth.validate_answer(c, task)
        if c["result"] == "candidate":
            require(
                not task.get("fixed") or c["kind"] in ("opposite", "not_opposite"), "限给定条件的实例"
            )
            require(
                all(c["example"][k] == v for k, v in task.get("fixed", {}).items()), "未保持对照条件"
            )
        dump(c).encode()
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        invalid = str(exc)[:180]
    candidate = invalid is None and c["result"] == "candidate"
    if candidate:
        semantic = (depth.signature(task["fixed"], task["branch"], task["axis"])
                    if "axis" in task else normalized(c, row["branch"]))
        checks = depth.evaluate(c, task)
        checks["replay"] = "python3 -m discovery replay " + key
    near = []
    after = 0
    while True:
        if candidate:
            latest = db.execute("SELECT coalesce(max(rowid),0) FROM candidates").fetchone()[0]
            near.extend(similar(db, c, after=after, through=latest))
        with atomic(db):
            require(db.execute(query, (key,)).fetchone() == row, "回执归属冲突")
            if invalid is not None:
                end(db, key, "invalid", invalid)
                follow(db, row, "修复格式，仅输出最终实例。" + invalid)
            elif not candidate:
                end(db, key, "none", c["reason"])
            elif db.execute("SELECT 1 FROM candidates WHERE rowid>?", (latest,)).fetchone():
                # Another slot committed first. Compare just its additions outside the lock.
                after = latest
                continue
            else:
                _save_candidate(db, row, c, task, semantic, checks, near)
            return


def _save_candidate(db, row, c, task, semantic, checks, near):
    key = row["id"]
    duplicate = db.execute(
        "SELECT c.id FROM candidates c JOIN jobs j USING(id) WHERE semantic=? AND evidence=?",
        (semantic, row["evidence"]),
    ).fetchone()
    db.execute(
        "INSERT INTO candidates VALUES(?,?,?,?,?,?,?,?,?)",
        (
            key,
            row["revision"],
            row["parent"],
            fingerprint(c),
            dump(c),
            semantic,
            dump(checks),
            checks["status"],
            dump(near),
        ),
    )
    event(db, key, checks["status"], checks["reason"])
    if duplicate and "axis" in task and row["parent"] == duplicate[0] and row["revision"] == 2:
        duplicate = None
    if duplicate and row["parent"] == duplicate[0]:
        old = db.execute(
            "SELECT body,state FROM candidates JOIN jobs USING(id) WHERE id=?", (duplicate[0],)
        ).fetchone()
        if old["state"] == "revise" and json.loads(old["body"])["derivation"] != c["derivation"]:
            duplicate = None
    if duplicate:
        end(db, key, "duplicate", "同一条件与规范化命题 " + duplicate[0])
        return
    end(db, key, "review", checks["reason"])
    if checks["status"] in ("refuted", "unsupported"):
        follow(db, row, "复查失败原因，收紧条件或更换可检验实例。" + dump(checks))
    elif checks["status"] == "proved" and c["kind"] == "opposite":
        event(db, key, "open_question", FOLLOW)
        if row["branch"] == "flat":
            enqueue(db, "response", row["evidence"], FOLLOW, key)


def follow(db, row, note):
    if row["revision"] >= 2:
        event(db, row["id"], "stopped", "两轮上限，需新增条件或证据。" + note)
        return
    child = db.execute(
        "SELECT id,state FROM jobs WHERE parent=? AND branch=?", (row["id"], row["branch"])
    ).fetchone()
    if child:
        if child["state"] == "queued":
            db.execute("UPDATE jobs SET note=note||? WHERE id=?", ("\n" + note, child["id"]))
        else:
            event(db, row["id"], "stopped", "已派修订版本，保留新增意见 " + note)
        return
    key = enqueue(db, row["branch"], row["evidence"], note, row["id"], row["revision"] + 1)
    db.execute("INSERT OR IGNORE INTO axes SELECT ?,field,idx,signature FROM axes WHERE job=?",
               (key, row["id"]))
    db.execute(
        "INSERT OR IGNORE INTO contrasts SELECT ?,anchor,inputs,signature||'/v2' FROM contrasts WHERE job=?",
        (key, row["id"]),
    )


def recover(db):
    # Caller owns the OS lock. No other worker can still be posting.
    with atomic(db):
        for row in db.execute("SELECT id,state FROM jobs WHERE state IN ('leased','sending')").fetchall():
            if row["state"] == "leased":
                end(db, row["id"], "queued", "未发出，回收租约")
            else:
                end(db, row["id"], "uncertain", "发送结果未知，须对账，不自动重发")
        block_dependents(db)
    for row in db.execute("SELECT id FROM jobs WHERE state='received'").fetchall():
        finish(db, row["id"])


def run_one(db, home, interval):
    if (
        home.name == "pilot"
        and db.execute("SELECT count(*) FROM events WHERE event='sent'").fetchone()[0] >= 10
    ):
        return
    src = freeze(home)
    plan(db, src)
    job = claim(db, src, interval)
    if not job:
        return
    return execute_claim(db, job)


def execute_claim(db, job, channel=None):
    key, messages = job
    try:
        local.check()
        with atomic(db):
            if db.execute("SELECT paused FROM control").fetchone()[0]:
                end(db, key, "queued", "已暂停")
                return key
            changed = db.execute("UPDATE jobs SET state='sending' WHERE id=? AND state='leased'", (key,))
            require(changed.rowcount == 1, "租约已变")
            event(db, key, "sent", fingerprint(messages))
        answer = local.complete(messages, channel) if channel else local.complete(messages)
    except local.ResourceStop as exc:
        with atomic(db):
            require(db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()[0] == "sending",
                    "任务归属已变")
            end(db, key, "resource_stopped", str(exc))
    except (local.Offline, ConnectionRefusedError) as exc:
        with atomic(db):
            attempts = db.execute("SELECT attempts FROM jobs WHERE id=?", (key,)).fetchone()[0]
            delay = min(3600, 30 * 2 ** min(attempts - 1, 7))
            db.execute("UPDATE jobs SET retry=? WHERE id=?", (time.time() + delay, key))
            db.execute("UPDATE control SET next=max(next,?)", (time.time() + delay,))
            end(db, key, "queued", f"接口未受理，退避 {delay}s {type(exc).__name__}")
    except (
        ValueError,
        OSError,
        KeyError,
        IndexError,
        TypeError,
        RecursionError,
        http.client.HTTPException,
    ) as exc:
        with atomic(db):
            end(db, key, "uncertain", "需核对 oMLX 回执 " + type(exc).__name__)
            block_dependents(db)
    else:
        with atomic(db):
            changed = db.execute("UPDATE jobs SET state='received',answer=? WHERE id=? AND state='sending'",
                                 (dump(answer), key))
            require(changed.rowcount == 1, "任务归属已变")
            event(db, key, "received", fingerprint(answer))
        finish(db, key)
    return key


def status(db):
    return {
        "pending_local": pending_local(db),
        "control": dict(db.execute("SELECT * FROM control").fetchone()),
        "jobs": [
            dict(r)
            for r in db.execute(
                "SELECT j.id,branch,revision,state,substr(reason,1,180) AS reason,retry,status,near "
                "FROM jobs j LEFT JOIN candidates USING(id) ORDER BY j.rowid"
            )
        ],
        "nodes": db.execute("SELECT count(*) FROM graph.nodes").fetchone()[0],
    }
