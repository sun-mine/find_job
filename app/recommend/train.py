"""Offline, point-in-time training. No training dependencies in the serving process."""

import argparse
from collections import defaultdict
from datetime import timedelta
import json
import math
from ..core.database import get_db
from ..portal.repository import query
from .models import FEATURES, tree_score, tower_weights, validate
from .pipeline import rule_score


def samples():
    # Only a real view is a sample. Freeze feedback after seven days from serving.
    rows = query("""SELECT r.request_id,r.pos,r.sent_at,r.features,r.context_tags,r.item_tags,
        r.clicked_at IS NOT NULL AS clicked,
        MAX(CASE a.action WHEN 'offer' THEN 4 WHEN 'interview' THEN 4
            WHEN 'applied' THEN 3 WHEN 'saved' THEN 2 ELSE 0 END) AS conversion
        FROM rec_results r LEFT JOIN rec_actions a
            ON a.request_id=r.request_id AND a.user_id=r.user_id AND a.source=r.source
            AND a.source_job_id=r.source_job_id AND a.created_at>=r.seen_at
            AND a.created_at<r.sent_at+INTERVAL 7 DAY
        WHERE r.seen_at IS NOT NULL AND r.sent_at<NOW()-INTERVAL 7 DAY
        GROUP BY r.request_id,r.pos ORDER BY r.sent_at,r.request_id,r.pos""")
    groups = defaultdict(list)
    for row in rows:
        features = json.loads(row["features"])
        if len(features) != len(FEATURES):
            continue
        groups[row["request_id"]].append(
            dict(
                time=row["sent_at"],
                x=features,
                context=json.loads(row["context_tags"]),
                tags=json.loads(row["item_tags"]),
                label=max(row["clicked"], row["conversion"]),
                clicked=row["clicked"],
            )
        )
    return list(groups.values())


def split(groups):
    useful = [g for g in groups if len({r["label"] for r in g}) > 1]
    if len(useful) < 10:
        raise ValueError("至少需要 10 组已满七天且反馈有差异的曝光请求。")
    cut = useful[int(len(useful) * 0.8)][0]["time"]
    train = [g for g in useful if g[0]["time"] + timedelta(days=7) <= cut]
    test = [g for g in useful if g[0]["time"] >= cut]
    if len(train) < 8 or len(test) < 2:
        raise ValueError("时间隔离后样本不足，需至少 8 组训练请求、2 组验证请求。")
    return train, test


def train_towers(groups):
    """Two separate embedding bags trained with pairwise logistic (BPR) loss."""
    import numpy as np

    rng = np.random.default_rng(42)
    user_words = sorted({w for g in groups for w in g[0]["context"]})
    item_words = sorted({w for g in groups for r in g for w in r["tags"]})
    users = {w: i for i, w in enumerate(user_words)}
    items = {w: i for i, w in enumerate(item_words)}
    pairs = []
    for g in groups:
        u = [users[w] for w in g[0]["context"]]
        if not u:
            continue
        for a in g:
            for b in g:
                if (
                    a["label"] > b["label"]
                    and a["tags"]
                    and b["tags"]
                    and a["tags"] != b["tags"]
                ):
                    pairs.append(
                        (
                            u,
                            [items[w] for w in a["tags"]],
                            [items[w] for w in b["tags"]],
                        )
                    )
    if not pairs:
        return None
    used_users = {i for u, _, _ in pairs for i in u}
    used_items = {i for _, a, b in pairs for i in a + b}
    U = rng.normal(0, 0.05, (len(users), 16))
    V = rng.normal(0, 0.05, (len(items), 16))
    for epoch in range(10):
        rng.shuffle(pairs)
        rate = 0.08 / (1 + epoch * 0.2)
        for u, i, j in pairs:
            x = U[u].sum(0) / math.sqrt(len(u))
            delta = V[i].sum(0) / math.sqrt(len(i)) - V[j].sum(0) / math.sqrt(len(j))
            step = rate / (1 + math.exp(min(40, float(x @ delta))))
            U[u] += step * delta / math.sqrt(len(u))
            V[i] += step * x / math.sqrt(len(i))
            V[j] -= step * x / math.sqrt(len(j))
    return dict(
        user={user_words[i]: U[i].tolist() for i in used_users},
        item={item_words[i]: V[i].tolist() for i in used_items},
    )


def compact(node):
    if "leaf_value" in node:
        return node["leaf_value"]
    if node["decision_type"] != "<=":
        raise ValueError("Only numeric features supported")
    return [
        node["split_feature"],
        node["threshold"],
        compact(node["left_child"]),
        compact(node["right_child"]),
    ]


def fit(groups):
    import numpy as np
    import lightgbm as lgb

    rows = [r for group in groups for r in group]
    X = np.array([r["x"] for r in rows], dtype=float)
    data = lgb.Dataset(
        X,
        label=[r["label"] for r in rows],
        group=[len(g) for g in groups],
        feature_name=FEATURES,
    )
    booster = lgb.train(
        dict(
            objective="lambdarank",
            metric="ndcg",
            learning_rate=0.06,
            num_leaves=9,
            min_data_in_leaf=3,
            min_data_in_bin=1,
            num_threads=1,
            verbosity=-1,
            seed=42,
            deterministic=True,
            force_col_wise=True,
        ),
        data,
        num_boost_round=40,
    )
    trees = [compact(t["tree_structure"]) for t in booster.dump_model()["tree_info"]]
    # Serve numeric trees without native libraries on the small web host.
    np.testing.assert_allclose(
        booster.predict(X, num_threads=1), [tree_score(trees, x) for x in X], atol=1e-7
    )
    if not any(isinstance(tree, list) for tree in trees):
        raise ValueError("没有可用的特征分裂，暂不生成模型。")
    return validate(dict(features=FEATURES, trees=trees, towers=train_towers(groups)))


def evaluate(groups, score):
    def dcg(labels):
        return sum((2**v - 1) / math.log2(i + 2) for i, v in enumerate(labels[:10]))

    ndcg = mrr = recall = 0
    for group in groups:
        labels = [r["label"] for r in sorted(group, key=score, reverse=True)]
        ideal = sorted(labels, reverse=True)
        ndcg += dcg(labels) / max(1, dcg(ideal))
        mrr += next((1 / (i + 1) for i, v in enumerate(labels[:10]) if v), 0)
        recall += sum(v > 0 for v in labels[:5]) / max(1, sum(v > 0 for v in labels))
    return {
        k: round(v / len(groups), 5)
        for k, v in (("ndcg@10", ndcg), ("mrr@10", mrr), ("recall@5", recall))
    }


def train():
    groups = samples()
    training, holdout = split(groups)
    model = fit(training)
    metrics = dict(
        train_requests=len(training),
        validation_requests=len(holdout),
        rules=evaluate(holdout, lambda r: rule_score(r["x"])),
        lambdarank=evaluate(holdout, lambda r: tree_score(model["trees"], r["x"])),
    )
    if model["towers"]:

        def dot(row):
            weights = tower_weights(model["towers"], row["context"])
            known = [weights[w] for w in row["tags"] if w in weights]
            return sum(known) / math.sqrt(max(1, len(known)))

        metrics["two_tower"] = evaluate(holdout, dot)
    db = get_db()
    with db.cursor() as c:
        c.execute(
            "INSERT INTO rec_models(metrics,artifact) VALUES (%s,%s)",
            (json.dumps(metrics), json.dumps(model, allow_nan=False)),
        )
        version = c.lastrowid
    db.commit()
    return dict(version=version, metrics=metrics, active=False)


def activate(version):
    db = get_db()
    with db.cursor() as c:
        if version:
            c.execute(
                "SELECT artifact FROM rec_models WHERE id=%s FOR UPDATE", (version,)
            )
            row = c.fetchone()
            if not row:
                raise ValueError("模型版本不存在")
            validate(json.loads(row["artifact"]))
        c.execute("UPDATE rec_models SET active=NULL WHERE active=1")
        if version:
            c.execute("UPDATE rec_models SET active=1 WHERE id=%s", (version,))
    db.commit()
    return dict(active=version)


def report():
    groups = samples()
    rows = [r for group in groups for r in group]
    return dict(
        requests=len(groups),
        views=len(rows),
        clicks=sum(r["clicked"] for r in rows),
        ctr=sum(r["clicked"] for r in rows) / max(1, len(rows)),
        applied_per_view=sum(r["label"] >= 3 for r in rows) / max(1, len(rows)),
        models=[
            dict(id=r["id"], active=bool(r["active"]), metrics=json.loads(r["metrics"]))
            for r in query(
                "SELECT id,active,metrics FROM rec_models ORDER BY id DESC LIMIT 20"
            )
        ],
    )


if __name__ == "__main__":
    from app import create_app
    from ..career.repository import init_tables

    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("init", "report", "train", "disable"):
        commands.add_parser(cmd)
    commands.add_parser("activate").add_argument("version", type=int)
    args = parser.parse_args()
    with create_app({"MYSQL_READ_TIMEOUT": 300}).app_context():
        try:
            if args.cmd == "init":
                init_tables()
                result = {"initialized": True}
            elif args.cmd == "report":
                result = report()
            elif args.cmd == "train":
                result = train()
            else:
                result = activate(args.version if args.cmd == "activate" else None)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except ValueError as error:
            parser.error(str(error))
