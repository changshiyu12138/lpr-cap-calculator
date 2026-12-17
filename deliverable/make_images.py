# -*- coding: utf-8 -*-
"""生成小红书配图：11颗雷 / 可主张金额 / 判决回测 / 封面"""
from PIL import Image, ImageDraw, ImageFont
import os

OUT = os.path.join(os.path.dirname(__file__), "images")
os.makedirs(OUT, exist_ok=True)

W = 1080
M = 60  # 左右边距

F_TITLE = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 54)
F_SUB   = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 30)
F_H     = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 34)
F_BODY  = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 27)
F_SMALL = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 23)
F_NUM   = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 64)

BG      = (250, 247, 240)
INK     = (32, 34, 38)
GRAY    = (110, 112, 118)
RED     = (176, 42, 42)
REDBG   = (252, 236, 234)
GREEN   = (28, 110, 74)
GOLDL   = (168, 132, 58)


def wrap(draw, text, font, maxw):
    """按像素宽度折行（中文逐字）"""
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur); cur = ""; continue
        t = cur + ch
        if draw.textlength(t, font=font) > maxw and cur:
            lines.append(cur); cur = ch
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


def canvas(h):
    img = Image.new("RGB", (W, h), BG)
    return img, ImageDraw.Draw(img)


def header(d, title, sub):
    d.rectangle([0, 0, W, 8], fill=GOLDL)
    y = 46
    d.text((M, y), title, font=F_TITLE, fill=INK)
    y += 74
    d.text((M, y), sub, font=F_SUB, fill=GRAY)
    return y + 54


def footer(d, y, text="材料为虚构脱敏样本 · 不构成法律意见"):
    d.line([M, y, W - M, y], fill=(214, 208, 196), width=1)
    d.text((M, y + 18), text, font=F_SMALL, fill=GRAY)
    return y + 70


# ---------- 图1：封面 ----------
def make_cover():
    img, d = canvas(1080)
    d.rectangle([0, 0, W, 10], fill=GOLDL)
    y = 90
    d.text((M, y), "朋友说年利率 15% 很便宜", font=ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 40), fill=GRAY)
    y += 70
    d.text((M, y), "我算出他实际在还", font=ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 40), fill=GRAY)
    y += 90
    d.text((M, y), "32.18%", font=ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 170), fill=RED)
    y += 210

    # 对比条
    d.rounded_rectangle([M, y, W - M, y + 130], 16, fill=REDBG, outline=(228, 176, 172), width=2)
    d.text((M + 32, y + 26), "合同写的利率", font=F_SMALL, fill=GRAY)
    d.text((M + 32, y + 62), "15%", font=ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 52), fill=INK)
    d.text((M + 380, y + 26), "法定上限（四倍LPR）", font=F_SMALL, fill=GRAY)
    d.text((M + 380, y + 62), "14.60%", font=ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 52), fill=GREEN)
    d.text((M + 760, y + 26), "倍数", font=F_SMALL, fill=GRAY)
    d.text((M + 760, y + 62), "2.2×", font=ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 52), fill=RED)
    y += 180

    d.text((M, y), "分母用你实际拿到的钱", font=F_H, fill=INK); y += 50
    d.text((M, y), "分子用你实际付出的所有钱", font=F_H, fill=INK); y += 70
    d.text((M, y), "这是全部算法。", font=F_SUB, fill=GRAY)

    footer(d, 940)
    img.save(os.path.join(OUT, "1-cover.png"))
    print("1-cover.png")


# ---------- 图2：11颗雷 ----------
ROWS = [
    ("1",  "1.2",      "砍头息：放款当日扣100万顾问费，到手900万",        "民法典670/司解26"),
    ("2",  "1.3",      "约定「该费用不属于利息」——自行定性不能规避审查",   "民法典680 / 146"),
    ("3",  "3.1",      "年利率15% 本身已超四倍LPR 14.6%",                 "司解25"),
    ("4",  "4.1",      "逾期违约金日万分之五 = 年化18.25%，超限",          "司解28"),
    ("5",  "4.2",      "逾期期间利息继续计算，与违约金叠加",               "司解29"),
    ("6",  "4.3",      "逾期超30日另付20%（200万）固定违约金",             "司解28/29"),
    ("7",  "5.1",      "项目管理费30万，签约即付、与放款捆绑",             "司解29"),
    ("8",  "5.2",      "每日500元「催收管理费」，藏在第五条末尾",          "司解29"),
    ("9",  "6.1",      "未付利息计入本金再计息，且前期利率已超限",         "司解27"),
    ("10", "7.1",      "约定「合同签订地法院」但未载明签订地，不可执行",   "—"),
    ("11", "1.1 vs 1.2","同时写「出借1000万」与「实际收到900万」，自相矛盾","—"),
]

def make_traps():
    img, d = canvas(1560)
    y = header(d, "这份合同埋了 11 颗雷", "AutoClaw 挖出 10 颗（含 #10 附带提示），我只补了 #11")

    for i, (num, clause, desc, ref) in enumerate(ROWS):
        bg = (255, 255, 255) if i % 2 == 0 else (246, 242, 234)
        d.rounded_rectangle([M, y, W - M, y + 92], 10, fill=bg)
        # 序号
        d.ellipse([M + 14, y + 26, M + 54, y + 66], fill=(GOLDL if num in ("10","11") else (60, 62, 68)))
        nf = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 22 if len(num) > 1 else 26)
        tw = d.textlength(num, font=nf)
        d.text((M + 34 - tw / 2, y + 34), num, font=nf, fill=(255, 255, 255))
        # 条款
        d.text((M + 74, y + 10), clause, font=F_SMALL, fill=GRAY)
        # 描述
        d.text((M + 74, y + 42), desc, font=F_BODY, fill=INK)
        # 依据（右下角，与描述分行不重叠）
        rw = d.textlength(ref, font=F_SMALL)
        d.text((W - M - 18 - rw, y + 68), ref, font=F_SMALL, fill=GOLDL)
        y += 100

    footer(d, y + 6)
    img.save(os.path.join(OUT, "2-traps.png"))
    print("2-traps.png")


# ---------- 图3：可主张金额 ----------
def make_amounts():
    img, d = canvas(900)
    y = header(d, "出借人实际能主张多少", "四倍LPR上限 14.6% · 已收利息性质款项 130 万")

    cards = [
        ("情形 A", "砍头息冲本金", "本金 900 万", "901.4 万", "对出借人相对有利", GREEN),
        ("情形 B", "两项费用都冲本金", "本金 870 万", "870 万", "超收 2.98 万", GOLD_L if False else GOLDL),
        ("逾期满 1 年", "情形A · 占用 2 年", "本金 900 万", "1032.8 万", "上限利息 262.8 万", RED),
    ]
    for i, (tag, note, p, amt, extra, col) in enumerate(cards):
        x0 = M + i * ((W - 2 * M) // 3)
        cw = (W - 2 * M) // 3 - 16
        d.rounded_rectangle([x0, y, x0 + cw, y + 230], 14, fill=(255, 255, 255), outline=(226, 220, 208), width=2)
        d.text((x0 + 22, y + 20), tag, font=F_H, fill=INK)
        d.text((x0 + 22, y + 66), note, font=F_SMALL, fill=GRAY)
        d.text((x0 + 22, y + 100), p, font=F_SMALL, fill=GRAY)
        d.text((x0 + 22, y + 140), amt, font=ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 44), fill=col)
        d.text((x0 + 22, y + 196), extra, font=F_SMALL, fill=GRAY)
    y += 270

    # 对比
    d.rounded_rectangle([M, y, W - M, y + 150], 14, fill=REDBG, outline=(228, 176, 172), width=2)
    d.text((M + 26, y + 20), "合同文本主张", font=F_SMALL, fill=GRAY)
    d.text((M + 26, y + 54), "本息 1150 万 + 违约金 200 万 + 逾期费用 ≈ 1350 万以上", font=F_H, fill=INK)
    d.text((M + 26, y + 108), "超出 14.6% 上限的部分，法院不予支持。", font=F_BODY, fill=RED)
    y += 190

    d.text((M, y), "谈判的锚点不是「能不能少还」，而是「法院最多支持多少」。", font=F_BODY, fill=GRAY)

    footer(d, 790)
    img.save(os.path.join(OUT, "3-amounts.png"))
    print("3-amounts.png")


# ---------- 图4：判决回测 ----------
def make_backtest():
    img, d = canvas(1030)
    y = header(d, "用真实判决书回测：法院用 360 天", "（2022）闽0121民初6464号 · 福建省闽侯县人民法院")

    d.rounded_rectangle([M, y, W - M, y + 118], 14, fill=(255, 255, 255), outline=(226, 220, 208), width=2)
    d.text((M + 24, y + 18), "法院原文口径", font=F_SMALL, fill=GRAY)
    d.text((M + 24, y + 52), "「1年2个月26天」= 12×30 + 2×30 + 26 = 446 天", font=F_H, fill=INK)
    y += 150

    rows = [
        ("计息段", "天数", "年利率", "判决金额", "我方复算", "结果"),
        ("2020-09-23 ~ 2021-12-19", "446", "15.4%", "38,157.78", "38,157.78", "一致"),
        ("2021-12-20 ~ 2022-01-19", "30",  "15.2%", "2,533.33",  "2,533.33",  "一致"),
    ]
    colx = [M + 16, M + 400, M + 500, M + 610, M + 745, M + 888]
    for ri, row in enumerate(rows):
        bg = (240, 236, 226) if ri == 0 else (255, 255, 255)
        d.rectangle([M, y, W - M, y + 62], fill=bg)
        for ci, cell in enumerate(row):
            if ri == 0:
                f = F_SMALL
            elif ci == 0:
                f = F_SMALL
            elif ci >= 4:
                f = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 27)
            else:
                f = F_BODY
            col = GRAY if ri == 0 else (GREEN if ci >= 4 else INK)
            d.text((colx[ci], y + 18), cell, font=f, fill=col)
        y += 62
    y += 40

    d.rounded_rectangle([M, y, W - M, y + 170], 14, fill=REDBG, outline=(228, 176, 172), width=2)
    d.text((M + 24, y + 18), "如果改用 ACT/365（金融行业常见口径）", font=F_SMALL, fill=GRAY)
    d.text((M + 24, y + 52), "段1：452 天 → 38,141.37（少 16.41 元）", font=F_BODY, fill=INK)
    d.text((M + 24, y + 92), "段2：30 天 → 2,498.63（少 34.70 元，偏 1.37%）", font=F_BODY, fill=INK)
    d.text((M + 24, y + 132), "计息期越短，偏差越大。", font=F_BODY, fill=RED)
    y += 210

    d.text((M, y), "5 份判决 / 2 个可对拍点 / 2 个完全一致（偏差 0.00 元）", font=F_BODY, fill=GRAY)

    footer(d, 915)
    img.save(os.path.join(OUT, "4-backtest.png"))
    print("4-backtest.png")


if __name__ == "__main__":
    make_cover()
    make_traps()
    make_amounts()
    make_backtest()
    print("done")
