"""Start menu only: returns connection settings, never opens a network socket."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import pygame as pg

from game.core.registry import BOARDS, DICE, SHOP

W, H = 1440, 960
GOLD, INK, MUTED = "#d6b66b", "#ede4d3", "#b9afbd"

BOARD_LABELS: dict[str, str] = {
    "basic": "운명의 길 · 기본 보드",
    "casino": "카지노 보드 (CASH 승부)",
    "angel_devil": "천사와 악마 보드",
    "turf_war": "땅따먹기 보드 (2:2)",
}


@dataclass(frozen=True)
class MenuChoice:
    mode: Literal["host", "join"]
    nickname: str
    player_count: int | None = None
    address: str | None = None
    board: str = "basic"


class Menu:
    def __init__(self) -> None:
        self.window = pg.display.set_mode((1200, 800), pg.RESIZABLE)
        pg.display.set_caption("WowDiceGame | THE DIVINE COVENANT")
        self.canvas = pg.Surface((W, H))
        self.background = pg.Surface((W, H))
        self.clock = pg.time.Clock()
        self.fonts: dict[tuple[int, bool, bool], pg.font.Font] = {}
        self.page = "home"
        self.nickname = "Player 1"
        self.address = ""
        self.count = 2
        self.board_ids = list(BOARDS.keys()) or ["basic"]
        self.board_idx = 0
        self.tab = 0
        self.focus: str | None = None
        self.error = ""
        self.buttons: list[tuple[pg.Rect, object]] = []
        self.fields: list[tuple[pg.Rect, str]] = []
        self.mouse = (0.0, 0.0)
        self.result: MenuChoice | None = None
        self.running = True
        for y in range(H):
            pg.draw.line(
                self.background, (21 + y * 5 // H, 23 - y * 6 // H, 37 - y * 5 // H), (0, y), (W, y)
            )
        for radius in (328, 372, 396):
            pg.draw.circle(self.background, "#35303a", (720, 480), radius, 2)
        for offset in (0, math.pi):
            pts = [
                (
                    720 + 372 * math.sin(offset + i * 2 * math.pi / 3),
                    480 - 372 * math.cos(offset + i * 2 * math.pi / 3),
                )
                for i in range(3)
            ]
            pg.draw.polygon(self.background, "#35303a", pts, 2)
        for i in range(48):
            a = i * math.tau / 48
            pg.draw.line(
                self.background,
                "#49403e",
                (720 + 382 * math.cos(a), 480 + 382 * math.sin(a)),
                (720 + 396 * math.cos(a), 480 + 396 * math.sin(a)),
                2,
            )
        pg.draw.rect(self.background, "#a88a50", (14, 14, W - 28, H - 28), 2, border_radius=10)
        for x, y, sx, sy in (
            (55, 55, 1, 1),
            (1385, 55, -1, 1),
            (55, 905, 1, -1),
            (1385, 905, -1, -1),
        ):
            pg.draw.lines(
                self.background, GOLD, False, [(x, y + sy * 75), (x, y), (x + sx * 100, y)], 2
            )

    def text(
        self,
        value: object,
        x: int,
        y: int,
        size: int = 24,
        color: str = INK,
        center: bool = False,
        serif: bool = False,
        bold: bool = False,
    ) -> None:
        key = (size, serif, bold)
        if key not in self.fonts:
            names = (
                "batang,applemyungjo,nanum myeongjo,noto serif cjk kr,unbatang,malgungothic"
                if serif
                else "malgungothic,applegothic,nanumgothic,noto sans cjk kr,undotum"
            )
            self.fonts[key] = pg.font.SysFont(names, size, bold=bold)
        img = self.fonts[key].render(str(value), True, color)
        self.canvas.blit(img, img.get_rect(center=(x, y)) if center else (x, y))

    def box(
        self,
        rect: tuple[int, int, int, int] | pg.Rect,
        fill: str = "#211e2a",
        border: str = "#81704e",
    ) -> None:
        pg.draw.rect(self.canvas, fill, rect, border_radius=8)
        pg.draw.rect(self.canvas, border, rect, 2, border_radius=8)

    def button(
        self,
        rect: tuple[int, int, int, int],
        label: str,
        action: object,
        sub: str = "",
        primary: bool = False,
    ) -> None:
        r = pg.Rect(rect)
        hover = r.collidepoint(self.mouse)
        self.box(
            r,
            ("#d6bb7e" if hover else "#b59a61") if primary else ("#40374e" if hover else "#282433"),
            "#e8d29b" if primary else "#88734f",
        )
        color = "#211c1d" if primary else INK
        self.text(label, r.centerx, r.centery - (10 if sub else 0), 28, color, True, bold=True)
        if sub:
            self.text(sub, r.centerx, r.centery + 20, 16, "#51402a" if primary else MUTED, True)
        self.buttons.append((r, action))

    def field(self, name: str, label: str, y: int) -> None:
        self.text(label, 350, y - 38, 22, GOLD)
        r = pg.Rect(350, y, 740, 66)
        self.box(r, "#15141e", GOLD if self.focus == name else "#77647f")
        value = getattr(self, name)
        self.text(
            value or ("방장 IP 주소 입력" if name == "address" else "닉네임 입력"),
            370,
            y + 17,
            26,
            INK if value else MUTED,
        )
        if self.focus == name:
            pg.draw.line(self.canvas, GOLD, (365, y + 52), (1075, y + 52), 1)
        self.fields.append((r, name))

    def title(self, title: str, sub: str) -> None:
        self.text(title, 720, 105, 58, GOLD, True, True, True)
        self.text(sub, 720, 166, 24, MUTED, True)
        for a, b in ((130, 650), (790, 1310)):
            pg.draw.line(self.canvas, "#a88a50", (a, 205), (b, 205), 2)
        pg.draw.polygon(self.canvas, GOLD, [(720, 195), (730, 205), (720, 215), (710, 205)])

    def draw(self) -> None:
        self.canvas.blit(self.background, (0, 0))
        self.buttons = []
        self.fields = []
        if self.page == "home":
            self.title("WowDiceGame", "T H E   D I V I N E   C O V E N A N T")
            for i, (label, sub, action) in enumerate(
                (
                    ("방 만들기", "CREATE ROOM", "host"),
                    ("방 참가하기", "JOIN ROOM", "join"),
                    ("게임 도감", "CODEX", "codex"),
                    ("게임 종료", "EXIT", "exit"),
                )
            ):
                self.button((450, 300 + i * 112, 540, 90), label, action, sub, i == 0)
            self.text("주사위를 굴려 당신의 운명을 결정하세요.", 720, 850, 24, GOLD, True, True)
            return
        if self.page in ("host", "join"):
            host = self.page == "host"
            self.title(
                "CREATE ROOM" if host else "JOIN ROOM",
                "새로운 운명의 여정" if host else "운명의 여정에 합류하세요",
            )
            self.box((300, 250, 840, 535))
            self.field("nickname", "N I C K N A M E", 320)
            if host:
                self.text("P L A Y E R S", 350, 420, 22, GOLD)
                for i, n in enumerate((2, 3, 4)):
                    self.button(
                        (350 + i * 250, 460, 240, 105),
                        str(n),
                        ("count", n),
                        "PLAYERS",
                        self.count == n,
                    )
                self.text("BOARD", 350, 610, 22, GOLD)
                cur_bid = self.board_ids[self.board_idx]
                b_label = BOARD_LABELS.get(cur_bid, cur_bid)
                b_rect = pg.Rect(610, 592, 480, 56)
                self.box(b_rect, "#282433", GOLD if b_rect.collidepoint(self.mouse) else "#88734f")
                self.text(f"{b_label} ▸", b_rect.centerx, b_rect.centery, 21, INK, center=True)
                self.buttons.append((b_rect, "next_board"))
            else:
                self.field("address", "H O S T   I P", 475)
                self.text("방장에게 받은 IP 주소를 입력하세요.", 350, 575, 22, MUTED)
            self.button(
                (350, 685, 740, 70), "방 생성하기" if host else "참가하기", "submit", primary=True
            )
            if self.error:
                self.text(self.error, 720, 805, 22, "#e5a2aa", True)
        else:
            self.title("CODEX", "운명의 기록서")
            for i, label in enumerate(("CASH", "주사위", "효과", "게임 규칙")):
                self.button((60 + i * 330, 240, 315, 62), label, ("tab", i), primary=i == self.tab)
            self.codex()
        self.button((500, 850, 440, 60), "시작 화면으로 돌아가기", "home")

    def codex(self) -> None:
        lucky = DICE["lucky_d6"]()
        basic = DICE["basic_d6"]()
        boost = next(e for e in lucky.effects if e.id == "core:boost")
        even = next(e for s in lucky.sides for e in s.effects if e.id == "core:coin_on_even")
        cost, amount = boost.int_param("cost"), boost.int_param("amount")
        price = SHOP["lucky_d6"]
        bonus = even.int_param("amount")
        if self.tab == 1:
            for i, (die, title) in enumerate(((basic, "기본 주사위"), (lucky, "행운의 주사위"))):
                x = 70 + i * 660
                self.box((x, 330, 640, 475))
                r = pg.Rect(x + 260, 355, 120, 120)
                self.box(r, "#51446e" if i else "#393747", GOLD)
                for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, 0)):
                    pg.draw.circle(
                        self.canvas, "#f0dfb4", (r.centerx + dx * 32, r.centery + dy * 32), 8
                    )
                self.text(title, x + 320, 520, 34, GOLD, True, True)
                self.text(die.id.upper(), x + 320, 562, 20, MUTED, True)
                self.text("눈금 : " + ", ".join(str(s.value) for s in die.sides), x + 35, 610, 24)
                self.text("짝수 보너스 · 부스트" if i else "특수 효과 없음", x + 35, 665, 24)
                self.text(f"구매 가격 : {price} CASH" if i else "기본 지급", x + 35, 745, 25, GOLD)
            return
        self.box((100, 330, 1240, 475))
        if self.tab == 0:
            sections = [
                ("획득", "코인 타일에 도착하면 2 CASH를 획득합니다."),
                ("주사위 구매", f"행운의 주사위 구매에 {price} CASH를 사용합니다."),
                ("효과 사용", f"부스트를 사용할 때 {cost} CASH를 소비합니다."),
            ]
        elif self.tab == 2:
            sections = [
                ("짝수 보너스", f"짝수 눈금이 나오면 {bonus} CASH를 획득합니다."),
                ("부스트", f"{cost} CASH를 지불하면 다음 굴림 결과가 +{amount} 증가합니다."),
                ("사용 조건", "턴당 1회 사용 가능하며 다음 굴림까지 효과가 유지됩니다."),
            ]
        else:
            sections = [
                ("이동", "주사위를 굴려 나온 눈금만큼 이동합니다."),
                ("행동", "가능한 효과를 사용하거나 주사위를 구매하고 턴을 종료합니다."),
                ("승리", "가장 먼저 도착 지점에 도달한 플레이어가 승리합니다."),
            ]
        for i, (title, desc) in enumerate(sections):
            y = 365 + i * 140
            self.text(title, 145, y, 30, GOLD, serif=True, bold=True)
            self.text(desc, 145, y + 52, 25)
            if i < 2:
                pg.draw.line(self.canvas, "#61513f", (145, y + 108), (1295, y + 108))

    def activate(self, action: object) -> None:
        self.error = ""
        self.focus = None
        pg.key.stop_text_input()
        if isinstance(action, tuple):
            if action[0] == "count" and isinstance(action[1], int):
                self.count = action[1]
            elif isinstance(action[1], int):
                self.tab = action[1]
        elif action == "next_board":
            self.board_idx = (self.board_idx + 1) % len(self.board_ids)
        elif action == "exit":
            self.running = False
        elif action == "submit":
            name = self.nickname.strip()
            address = self.address.strip()
            if not name:
                self.error = "닉네임을 입력하세요."
                return
            if self.page == "join" and not address:
                self.error = "방장 IP 주소를 입력하세요."
                return
            chosen_board = self.board_ids[self.board_idx]
            self.result = (
                MenuChoice("host", name, self.count, board=chosen_board)
                if self.page == "host"
                else MenuChoice("join", name, address=address)
            )
            self.running = False
        elif isinstance(action, str):
            self.page = action

    def run(self) -> MenuChoice | None:
        while self.running:
            w, h = self.window.get_size()
            scale = min(w / W, h / H)
            dw, dh = max(1, int(W * scale)), max(1, int(H * scale))
            ox, oy = (w - dw) // 2, (h - dh) // 2

            def logical(
                pos: tuple[int, int], ox: int = ox, oy: int = oy, scale: float = scale
            ) -> tuple[float, float]:
                return ((pos[0] - ox) / scale, (pos[1] - oy) / scale)

            self.mouse = logical(pg.mouse.get_pos())
            self.draw()
            for e in pg.event.get():
                if e.type == pg.QUIT:
                    self.running = False
                elif e.type == pg.KEYDOWN and e.key == pg.K_ESCAPE:
                    if self.page == "home":
                        self.running = False
                    else:
                        self.activate("home")
                elif e.type == pg.MOUSEBUTTONDOWN and e.button == 1:
                    p = logical(e.pos)
                    field = next((name for r, name in self.fields if r.collidepoint(p)), None)
                    if field:
                        self.focus = field
                        pg.key.start_text_input()
                    else:
                        self.focus = None
                        pg.key.stop_text_input()
                        for r, action in self.buttons:
                            if r.collidepoint(p):
                                self.activate(action)
                                break
                elif e.type == pg.TEXTINPUT and self.focus:
                    limit = 20 if self.focus == "nickname" else 64
                    setattr(self, self.focus, (getattr(self, self.focus) + e.text)[:limit])
                elif e.type == pg.KEYDOWN and self.focus:
                    if e.key == pg.K_BACKSPACE:
                        setattr(self, self.focus, getattr(self, self.focus)[:-1])
                    elif e.key == pg.K_RETURN:
                        self.activate("submit")
                    elif e.key == pg.K_TAB and self.page == "join":
                        self.focus = "address" if self.focus == "nickname" else "nickname"
            self.window.fill("#141620")
            self.window.blit(pg.transform.smoothscale(self.canvas, (dw, dh)), (ox, oy))
            pg.display.flip()
            self.clock.tick(60)
        return self.result


def run_menu() -> MenuChoice | None:
    """Call on main thread. Return host/join settings or None on exit.

    Caller owns network connection, waiting and Game.new; no networking here.
    """
    pg.init()
    try:
        return Menu().run()
    finally:
        pg.quit()
