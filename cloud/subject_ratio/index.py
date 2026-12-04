"""FunctionGraph 事件函数：单个学生一周内的科目时长与占比。

入口：index.handler

入参 event:
    {
      "student_id": 12,
      "records": [
        {"subject_id": 1, "subject_name": "数学", "minutes": 25},
        {"subject_id": 1, "subject_name": "数学", "minutes": 25}
      ]
    }

出参:
    {
      "status": "ok",
      "student_id": 12,
      "total_minutes": 50,
      "subjects": [
        {"subject_id": 1, "subject_name": "数学", "minutes": 50, "ratio": 100.0}
      ]
    }

规则（与第 2 周验收口径一致）：
- 分母是全部科目分钟之和，不是单科最大值；
- 无有效记录时 total_minutes=0，subjects 为空列表，绝不返回 NaN；
- 分钟数 <= 0 的记录直接丢弃，不做猜测式修正；
- 占比保留两位小数，按分钟降序、科目名升序排列。
"""


def handler(event, context):
    student_id = event.get("student_id") if isinstance(event, dict) else None
    records = event.get("records") or [] if isinstance(event, dict) else []

    buckets = {}
    total = 0
    for record in records:
        minutes = int(record.get("minutes", 0))
        if minutes <= 0:
            continue
        subject_id = int(record["subject_id"])
        bucket = buckets.setdefault(
            subject_id,
            {
                "subject_id": subject_id,
                "subject_name": str(record.get("subject_name", "")),
                "minutes": 0,
            },
        )
        bucket["minutes"] += minutes
        total += minutes

    subjects = []
    for bucket in buckets.values():
        bucket["ratio"] = round(bucket["minutes"] * 100 / total, 2) if total else 0.0
        subjects.append(bucket)

    subjects.sort(key=lambda item: (-item["minutes"], item["subject_name"]))

    return {
        "status": "ok",
        "student_id": student_id,
        "total_minutes": total,
        "subjects": subjects,
    }
