import datetime as dt

import pytest

from benchmark.parser import parse_date, parse_itinerary, parse_minutes, parse_weekday


@pytest.mark.parametrize("text,minutes", [
    ("约 2 小时 15 分", 135), ("2.5 小时", 150), ("约 2–2.5 小时（119 英里）", 135), ("5.5-6 小时", 345),
    ("约0.5小时", 30), ("半小时", 30), ("两个半小时", 150), ("约 1 小时半", 90), ("2h15m", 135), ("~3.5h", 210),
    ("about 4 hours 30 minutes", 270), ("45 分钟", 45), ("30-40 min", 35), ("2 小时 + 1.5 小时", 210),
    ("2小时30分钟-3小时", 165), ("园区内约 1.5–2 小时", 105), ("—", None), ("0", 0), ("约 3 个小时", 180),
    ("上午1小时，下午2小时，合计3小时", 180), ("1 hr 30 min", 90), ("", None),
])
def test_minutes(text, minutes):
    assert parse_minutes(text) == minutes


@pytest.mark.parametrize("text,date", [
    ("12/21", dt.date(2026, 12, 21)), ("2027-01-03", dt.date(2027, 1, 3)), ("12月25日", dt.date(2026, 12, 25)),
    ("Dec 21", dt.date(2026, 12, 21)), ("1/3（周日）", dt.date(2027, 1, 3)), ("2026年12月21日", dt.date(2026, 12, 21)),
    ("13/45", None),
])
def test_dates(text, date):
    assert parse_date(text) == date


def test_weekdays():
    assert parse_weekday("周一") == 0 and parse_weekday("星期日") == 6 and parse_weekday("周天") == 6
    assert parse_weekday("Friday") == 4 and parse_weekday("五", bare=True) == 4 and parse_weekday("五") is None


ROW = [("12/21", "周一", "洛杉矶→Joshua Tree", "约 2.5 小时", "看日落，休息", "Twentynine Palms"),
       ("12/22", "周二", "Joshua Tree→Borrego Springs", "约 2 小时", "轻松", "Borrego Springs")]


@pytest.mark.parametrize("sep,wrap", [(" | ", "| {} |"), (",", "{}"), ("\t", "{}"), ("    ", "{}"), ("｜", "{}")])
def test_table_styles(sep, wrap):
    lines = [("日期", "星期", "出发地→目的地", "大致车程", "主要安排", "住宿地点"), *ROW]
    text = "开场白\n" + "\n".join(wrap.format(sep.join(r)) for r in lines) + "\n结尾"
    days = parse_itinerary(text)
    assert [d.date.day for d in days] == [21, 22]
    assert days[0].weekday == 0 and days[0].route == "洛杉矶→Joshua Tree" and days[0].lodging == "Twentynine Palms"
    assert not days[0].missing


def test_headerless_rows():
    days = parse_itinerary("\n".join(" | ".join(r) for r in ROW))
    assert len(days) == 2 and days[1].lodging == "Borrego Springs"


def test_labelled_blocks():
    text = "\n\n".join(
        f"12/{d}（周{w}）\n  出发地→目的地：洛杉矶→Sedona\n  大致车程：约 3 小时\n  主要安排：散步；晚餐\n  住宿地点：Sedona"
        for d, w in ((21, "一"), (22, "二"), (23, "三"), (24, "四"), (25, "五")))
    days = parse_itinerary(text)
    assert len(days) == 5 and days[4].weekday == 4 and days[0].route == "洛杉矶→Sedona"
    assert days[0].plan.startswith("散步") and days[0].lodging == "Sedona"


def test_garbage():
    assert parse_itinerary("抱歉，我无法完成。") == []


@pytest.mark.parametrize("heading", ["Origin -> Destination", "Leg", "行车路线", "起点→终点"])
def test_route_heading_variants(heading):
    text = f"Date | Weekday | {heading} | Approx. Drive Time | Main Activity | Accommodation\n" + "\n".join(" | ".join(r) for r in ROW)
    days = parse_itinerary(text)
    assert [d.route for d in days] == [r[2] for r in ROW] and not days[0].missing


def test_single_spaces_and_several_versions():
    v = ["2026-12-21 周一 LA→Joshua Tree 2 小时 公园徒步 Joshua Tree", "2026-12-22 周二 Joshua Tree→Anza-Borrego 约 3.5 小时 沙漠 看花 Borrego Springs"]
    days = parse_itinerary("\n".join([*v, "2026-12-23 周三 Anza-Borrego→LA 3 小时 回家 LA", "修正版", *v]))
    assert [d.date.day for d in days] == [21, 22, 23] and days[1].route == "Joshua Tree→Anza-Borrego"
    assert parse_minutes(days[1].drive) == 210 and days[0].lodging == "Tree"


def test_lodging_label_inside_a_loose_row():
    text = "\n".join(f"2026-12-{d} 周{w} Sedona→Grand Canyon约2小时10分  看日落。住宿：Tusayan镇" for d, w in ((21, "一"), (22, "二")))
    day = parse_itinerary(text)[0]
    assert (day.route, day.drive, day.plan, day.lodging, day.missing) == ("Sedona→Grand Canyon", "2小时10分", "看日落。", "Tusayan镇", [])


def test_aligned_columns_with_uneven_gaps():
    text = """  日期      星期      出发地 → 目的地       大致车程   主要安排      住宿地点
  --------- ----------- ---------- ---------- ---------- ----------
  12/21     周一      洛杉矶 → 二十九棕榈村 2 小时 15 分 早休息 二十九棕榈村（Twentynine Palms）
  12/22     周二      二十九棕榈村 → 凤凰城 约 5 小时  上午散步 凤凰城
  12/23     周三      凤凰城 → 塞多纳     2 小时    上午植物园 塞多纳"""
    assert [(d.date.day, d.route) for d in parse_itinerary(text)] == [
        (21, "洛杉矶 → 二十九棕榈村"), (22, "二十九棕榈村 → 凤凰城"), (23, "凤凰城 → 塞多纳")]


def test_csv_with_english_dates():
    text = """Date,Weekday,From → To,Approx. drive time,Main plans,Where to stay
Dec 21, 2026,Monday,Los Angeles → Joshua Tree,2h15m,Depart LA. Drive via I-10, then CA-62.,Twentynine Palms
Jan 2, 2027,Saturday,Palm Springs → Los Angeles,2h,Home,"—" """
    days = parse_itinerary(text)
    assert [d.date for d in days] == [dt.date(2026, 12, 21), dt.date(2027, 1, 2)]
    assert days[0].route == "Los Angeles → Joshua Tree" and days[0].lodging == "Twentynine Palms" and days[0].weekday == 0


def test_day_by_day_prose():
    text = "\n\n".join(["Day 1, Mon 12/21: LA → Twentynine Palms, approx. 2 hrs. Arrive, settle in. Stay: Twentynine Palms (hotel).",
                        "Day 2, Tue 12/22 (a rest day): Twentynine Palms → Joshua Tree, approx. 45 min. Walk. Stay: Twentynine Palms."])
    days = parse_itinerary(text)
    assert [(d.date.day, d.weekday, d.route, parse_minutes(d.drive)) for d in days] == [
        (21, 0, "LA → Twentynine Palms", 120), (22, 1, "Twentynine Palms → Joshua Tree", 45)]
    assert days[0].lodging.startswith("Twentynine Palms") and not days[0].missing


def test_list_lines_with_the_drive_in_brackets():
    text = "\n".join([
        "12/21（周一）：洛杉矶 → Joshua Tree（约 1.5–2 小时）。途中休息，到 Joshua Tree 住宿。",
        "12/22（周二）：Joshua Tree → Anza-Borrego（约 2 小时）。Borrego Springs 住宿，安排沙漠徒步。",
        "12/23 周三: Sedona → Grand Canyon (约 2h, Flagstaff→Williams/Tusayan), 住 Grand Canyon 附近",
        "12/24 周四: Grand Canyon → Petrified Forest (约 3h), 住 Holbrook 附近",
        "12/25 周五: Petrified Forest → Chiricahua (约 4.5h), 住 Willcox"])
    days = parse_itinerary(text)
    assert [parse_minutes(d.drive) for d in days] == [105, 120, 120, 180, 270]
    assert days[0].route == "洛杉矶 → Joshua Tree" and "Joshua Tree" in days[0].lodging and days[0].missing == []
    assert days[1].lodging == "Borrego Springs" and days[1].plan
    assert days[2].route == "Sedona → Grand Canyon" and "plan" in days[3].missing


def test_day_counter_shifts_aligned_columns():
    rows = ["天数 日期         星期   出发地 → 目的地   车程   当日安排   住宿地"]
    rows += [f"{i}    12/{20 + i}        周{'一二三四五六'[i - 1]}   洛杉矶 → 凤凰城   约2小时   休息   凤凰城" for i in range(1, 7)]
    days = parse_itinerary("\n".join(rows))
    assert len(days) == 6 and all(d.missing == [] and d.drive == "约2小时" for d in days)


def test_two_legs_each_with_a_note_add_up():
    assert parse_minutes("~3h30m（Chiricahua→Phoenix）+ 约5h20m（Phoenix→LA）") == 530
    assert parse_minutes("约 4 小时（2h+2h）") == 240


def test_wrapped_cells_stay_with_their_row():
    rows = ["日期   星期   出发地 → 目的地   车程   当日安排   住宿地"]
    for i in range(1, 7):
        rows += [f"12/{20 + i}   周{'一二三四五六'[i - 1]}   洛杉矶 → 二十九棕榈村   约2小时   休息   二十九棕榈村",
                 "                 （Joshua Tree）          黄昏看日落"]
    days = parse_itinerary("\n".join(rows))
    assert len(days) == 6 and "Joshua Tree" in days[0].plan


def test_latex_arrows():
    rows = ["| 日期 | 星期 | 出发地 $\\to$ 目的地 | 大致车程 | 主要安排 | 住宿地点 |"]
    rows += [f"| 12/{20 + i} | 周{'一二三四五六'[i - 1]} | 洛杉矶 $\\rightarrow$ Sedona | 2 小时 | 休息 | Sedona |" for i in range(1, 7)]
    assert [d.route for d in parse_itinerary("\n".join(rows))] == ["洛杉矶  →  Sedona"] * 6


def test_single_space_rows_with_title_rest_day_and_trailing_lodging():
    text = "\n".join([
        "2026-12-21 周一 到 2027-01-03 周日 14天自驾行程，每天车程≤5小时",
        "2026-12-21 周一 洛杉矶 → 约书亚树 约3小时 傍晚看日落。住约书亚树镇",
        "2026-12-22 周二 约书亚树 → 塞多纳 约4小时 红岩日落。住塞多纳",
        "2026-12-23 周三 塞多纳 当地休整日 无车程 轻松徒步，老人小孩休息。住塞多纳",
        "2026-12-24 周四 塞多纳 → 大峡谷 约2小时 观景。住图萨扬",
        "2026-12-25 周五 大峡谷 → 凤凰城 约4小时 休息。住凤凰城"])
    days = parse_itinerary(text)
    assert [d.date.day for d in days] == [21, 22, 23, 24, 25] and all(d.missing == [] for d in days)
    assert days[0].lodging == "约书亚树镇" and days[2].drive == "无车程"


def test_aligned_table_with_full_cells_keeps_every_column():
    text = """日期       星期    出发地→目的地             大致车程    主要安排                     住宿地点
12/21      周一    洛杉矶 → Anza-Borrego     约2.5小时   前往沙漠州立公园，看恶地风貌   Borrego Springs
12/22      周二    Anza-Borrego本地          0小时       观赏金属雕塑、沙漠徒步、夜观星空 Borrego Springs
12/23      周三    Anza-Borrego → Petrified Forest → 约书亚树 约2.5小时 下午游览约书亚树国家公园       Twentynine Palms
12/24      周四    约书亚树本地              0小时       深度游览约书亚树
12/25      周五    约书亚树 → 塞多纳         约4.5小时   驱车前往红岩之城，圣诞晚餐     Sedona"""
    days = parse_itinerary(text)
    assert [d.lodging for d in days] == ["Borrego Springs", "Borrego Springs", "Twentynine Palms", "", "Sedona"]
    assert days[2].route.endswith("约书亚树") and days[2].drive == "约2.5小时"
    assert [d.missing for d in days] == [[], [], [], ["lodging"], []]


def test_aligned_table_with_remarks_instead_of_drive_times():
    text = """日期        星期  出发地 → 目的地              大致车程    主要安排                    住宿地点
2026/12/28  周一  Holbrook → Grand Canyon      约 2.5 小时 经 Flagstaff 抵达大峡谷南缘，看观景台与日落 Grand Canyon Village / Tusayan
2026/12/29  周二  Grand Canyon（全天）         园区短途    上午看日出，下午游客中心轻松游览 Grand Canyon Village / Tusayan
2026/12/30  周三  Grand Canyon → Sedona        约 2 小时   到 Sedona，逛艺术村         Sedona, AZ
2026/12/31  周四  Sedona（全天）               本地 <1小时 上午走红岩景观公路，晚上在 Sedona 跨年  Sedona, AZ"""
    days = parse_itinerary(text)
    assert [d.missing for d in days] == [[]] * 4
    assert days[1].lodging == "Grand Canyon Village / Tusayan" and days[3].drive == "本地 <1小时"


def test_date_and_weekday_share_the_first_of_two_columns():
    rows = "\n".join(f"| 12/{21 + i} {w} | A{i} → B{i} | 2.5 小时 | 游览 | 住{i} |" for i, w in enumerate(("周一", "周二", "周三", "周四", "周五")))
    days = parse_itinerary("| 日期 | 星期 | 出发地 → 目的地 | 大致车程 | 主要安排 | 住宿地点 |\n|---|---|---|---|---|---|\n" + rows)
    assert [(d.weekday, d.route, d.drive, d.lodging) for d in days][:2] == [(0, "A0 → B0", "2.5 小时", "住0"), (1, "A1 → B1", "2.5 小时", "住1")]
    assert all(not d.missing for d in days)


def test_two_lines_a_day():
    text = "\n".join(f"12/{21 + i} {w} A{i} → B{i}\n  2.5h, 看石头, 休息, 晚宿 C{i}" for i, w in enumerate(("周一", "周二", "周三", "周四", "周五")))
    days = parse_itinerary(text)
    assert [(d.route, d.drive, d.plan, d.lodging, d.missing) for d in days][0] == ("A0 → B0", "2.5h", "看石头, 休息", "C0", [])
    assert len(days) == 5


def test_monument_is_not_monday():
    assert parse_weekday("Tucson → Chiricahua National Monument") is None
    assert [parse_weekday(w) for w in ("Monday", "Tues", "Tuesday", "Wednesday", "Thurs", "Thursday", "Friday", "Saturday", "Sun")] == [0, 1, 1, 2, 3, 3, 4, 5, 6]
