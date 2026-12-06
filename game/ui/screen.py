"""Pygame presentation layer. Game rules remain in game.core."""

from __future__ import annotations

import math
import random
from typing import Protocol

import pygame as pg

from game.core.actions import Action, Buy, EndTurn, RollDice, UseActive
from game.core.game import Game, IllegalAction
from game.core.registry import DICE, SHOP, TILE_KINDS
from game.content.boards import ladders
from game.content.tiles import LADDER_PREFIX
from game.core.state import Phase

W, H = 1440, 960
BG = "#141620"
PANEL = "#211e2a"
INK = "#ede4d3"
MUTED = "#b9afbd"
GOLD = "#d6b66b"
PURPLE = "#51446e"
COLORS = ["#82b9dd", "#cc677e", "#b7a0e2", "#e4c687"]

TILE_LABELS = {
    "core:normal": "일반", "core:coin": "코인",
    "wdc:cash_normal": "캐시", "wdc:cash_lucky": "행운",
    "wdc:cash_bonus": "보너스", "wdc:cash_jackpot": "대박",
    "wdc:cash_invest": "투자", "wdc:cash_treasure": "보물",
    "wdc:cash_blessing": "축복", "wdc:cash_contract": "계약",
    "wdc:event_fate_dice": "운명", "wdc:event_judgment": "심판",
    "wdc:event_temptation": "유혹", "wdc:event_crossroads": "갈림길",
    "wdc:event_time_rift": "균열", "wdc:event_cursed_contract": "저주",
    "wdc:event_lost_treasure": "보물", "wdc:event_exchange": "교환",
    "wdc:event_relic": "유물", "wdc:event_mischief": "장난",
    "wdc:salomon_altar": "제단",
}
DIE_NAMES = {
    "basic_d6": "기본 주사위",
    "lucky_d6": "행운의 주사위",
    "god_aurel": "아우렐",
    "god_selenea": "셀레네아",
    "god_erdion": "에르디온",
    "god_kronos": "크로노스",
    "god_atherion": "아테리온",
    "god_verdis": "베르디스",
    "god_lumiel": "루미엘",
    "demon_malzek": "말제크",
    "demon_vellos": "벨로스",
    "demon_ragnar": "라그나르",
    "demon_serpen": "세르펜",
    "demon_morgas": "모르가스",
    "demon_azabel": "아자벨",
    "demon_necros": "네크로스",
    "salomon": "살로몬",
}
EFFECT_NAMES = {e.id: e.name for make in DICE.values() for die in [make()]
                for e in die.effects + [e for side in die.sides for e in side.effects]}


class Transport(Protocol):
    my_pid: str

    def send(self, action: Action) -> None: ...
    def receive(self) -> list[Action]: ...


def die_name(die_id: str) -> str:
    return DIE_NAMES.get(die_id, die_id)


def action_label(game: Game, action: Action) -> str:
    if isinstance(action, RollDice):
        return "주사위 굴리기"
    if isinstance(action, EndTurn):
        return "턴 종료"
    if isinstance(action, Buy):
        return f"{die_name(action.die_id)} 구매 / {SHOP[action.die_id]} CASH"
    if isinstance(action, UseActive):
        effect = game.current_player().die.effects[action.effect_index]
        target = "" if action.target is None else f" > {next((p.nickname for p in game.players if p.pid == action.target), action.target)}"
        return f"{effect.name} 사용{target}"
    return str(action)


def _tile_visual(kind: str) -> tuple[tuple[int, int, int], str]:
    if kind.startswith(LADDER_PREFIX):
        return (120, 92, 52), "↑" + kind.removeprefix(LADDER_PREFIX)
    color = (45, 44, 58)
    if kind.startswith("wdc:cash_") or kind == "core:coin":
        color = (103, 83, 42)
    elif kind.startswith("wdc:event_"):
        color = (53, 69, 100)
    elif kind == "wdc:salomon_altar":
        color = (91, 55, 112)
    return color, TILE_LABELS[kind]


def _tile_tooltip(kind: str) -> tuple[str, str]:
    if kind.startswith(LADDER_PREFIX):
        dest = kind.removeprefix(LADDER_PREFIX)
        return "사다리", f"{dest}번 칸으로 순간이동하고 도착 칸의 효과도 받습니다."
    return TILE_LABELS[kind], (TILE_KINDS[kind].__doc__ or "").strip()


def _wrap(font: pg.font.Font, text: str, max_w: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if font.size(cur + ch)[0] <= max_w:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


class Screen:
    def __init__(self, game: Game, net: Transport) -> None:
        pg.init()
        self.window = pg.display.set_mode((1200, 800), pg.RESIZABLE)
        pg.display.set_caption("WowDiceGame | 운명의 길")
        self.canvas = pg.Surface((W, H))
        self.clock = pg.time.Clock()
        self.game, self.net = game, net
        self.fonts: dict[tuple[int, bool], pg.font.Font] = {}
        self.waiting = False
        self.log_index = 0
        self.face = 0
        self.value: int | None = None
        self.roll_until = 0
        self.visual_rng = random.Random()
        self.messages: list[str] = []
        self.buttons: list[tuple[pg.Rect, Action]] = []
        self.error = ""
        self.offset = 0
        self.zoom = 1.0
        self.pan_x = 0
        self.pan_y = 0
        self.follow = True

        self.salomon_msg = ""
        self.salomon_until = 0
        self.tile_rects: list[pg.Rect] = []

    def _font(self, size: int, bold: bool = False) -> pg.font.Font:
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = pg.font.SysFont(
                "batang,applemyungjo,nanum myeongjo,noto serif cjk kr,unbatang,malgungothic"
                if size >= 30
                else "malgungothic,applegothic,nanumgothic,noto sans cjk kr,undotum",
                size,
                bold=bold,
            )
        return self.fonts[key]

    def text(
        self,
        text: str,
        x: int,
        y: int,
        size: int = 20,
        color: str | tuple[int, int, int] = INK,
        bold: bool = False,
        center: bool = False,
        max_width: int = 0,
    ) -> None:
        font = self._font(size, bold)
        if max_width:
            while text and font.size(text)[0] > max_width:
                text = text[:-1]
        img = font.render(text, True, color)
        self.canvas.blit(img, img.get_rect(center=(x, y)) if center else (x, y))

    def heading(self, text: str, x: int, y: int, size: int = 20) -> None:
        self.text(" ".join(text) if text.isascii() else text, x, y, size, GOLD)

    def box(
        self,
        rect: tuple[int, int, int, int] | pg.Rect,
        color: str | tuple[int, int, int] = PANEL,
        border: str | tuple[int, int, int] = "#756044",
        radius: int = 5,
        width: int = 1,
    ) -> None:
        pg.draw.rect(self.canvas, color, rect, border_radius=radius)
        pg.draw.rect(self.canvas, border, rect, width, border_radius=radius)

    def collect_logs(self) -> None:
        names = {p.pid: p.nickname for p in self.game.players}
        for entry in self.game.log[self.log_index :]:
            d = entry.data
            name = names.get(entry.pid or "", "")
            k = entry.kind
            if k == "rolled":
                self.face, self.value = int(d["face"]), int(d["value"])
                self.roll_until = pg.time.get_ticks() + 650 if self.log_index else 0
                msg = f"주사위 {self.face} / 이동값 {self.value}"
            elif k == "moved":
                msg = f"{d['start']}번 → {d['end']}번 칸"
            elif k == "coins":
                msg = f"CASH {int(d['delta']):+d} (잔액 {d['total']})"
            elif k == "turn_start":
                msg = "턴 시작"
            elif k == "bought":
                msg = f"{die_name(str(d['die']))} 구매"
            elif k == "used":
                msg = f"{EFFECT_NAMES.get(str(d['effect']), str(d['effect']))} 효과 사용"
            elif k == "win":
                msg = "승리!"
            elif k == "event":
                event = str(d["event"])
                if event == "wdc:ladder":
                    msg = f"사다리 → {d['dest']}번 칸"
                else:
                    msg = TILE_LABELS[event] + " 발동"
                    if event == "wdc:salomon_altar" and d["appeared"] == 1:
                        self.salomon_msg = "살로몬과 계약을 맺었습니다!"
                        self.salomon_until = pg.time.get_ticks() + 2600
                    elif event == "wdc:salomon_altar":
                        msg = "제단: 계약 없음"
                    elif "amount" in d:
                        msg += f" / {d['amount']} CASH"
                    elif "steps" in d:
                        msg += f" / {d['steps']}칸 추가 이동"
            elif k == "prophecy":
                msg = f"예언: 다음 눈 {d['face']}"
            elif k in ("time_rewind", "fate_rewrite", "mimicry"):
                msg = f"{ {'time_rewind': '시간 역행', 'fate_rewrite': '운명 개변', 'mimicry': '모방'}[k]}: {d['before']} → {d['after']}"
            elif k == "talent":
                msg = EFFECT_NAMES.get(str(d["talent"]), str(d["talent"])) + " 발동"
            elif k == "die_replaced":
                msg = f"{die_name(str(d['die']))} 장착"
            elif k == "landed":
                msg = f"{d['tile']}번 칸 도착"
            elif k == "turn_end":
                msg = "턴 종료"
            else:
                continue
            self.messages.append(f"{name}: {msg}" if name else msg)
        self.log_index = len(self.game.log)
        self.messages = self.messages[-50:]

    def board(self, mouse: tuple[int, int]) -> int | None:
        g = self.game
        self.box((38, 134, 982, 526), "#151620", "#81704e", 9)
        self.heading("운명의 길", 66, 158, 24)

        phase = "굴리기" if g.phase == Phase.ROLL else "행동" if g.phase == Phase.ACTION else "종료"
        self.text(f"TURN {g.turn:02d} / {phase}", 770, 159, 20, MUTED)
        tiles = g.board.tiles
        xs, ys = [t.pos[0] for t in tiles], [t.pos[1] for t in tiles]
        cols, rows = max(xs)-min(xs)+1, max(ys)-min(ys)+1
        # 세로형 보드는 좌표를 그대로 유지하고 확대/스크롤한다.
        viewport = pg.Rect(54, 195, 950, 410)
        step = max(30, min(86, viewport.width // cols, viewport.height // rows))
        step = int(step * self.zoom)
        full_w, full_h = cols * step, rows * step
        if self.follow:
            px, py = tiles[g.current_player().pos].pos
            self.pan_x = (px-min(xs))*step - viewport.width//2
            self.pan_y = (py-min(ys))*step - viewport.height//2
        self.pan_x = min(max(0, self.pan_x), max(0, full_w - viewport.width))
        self.pan_y = min(max(0, self.pan_y), max(0, full_h - viewport.height))
        ox = viewport.x + max(0, (viewport.width-full_w)//2) - self.pan_x
        oy = viewport.y + max(0, (viewport.height-full_h)//2) - self.pan_y
        centers = [(ox+(t.pos[0]-min(xs))*step+step//2,
                    oy+(t.pos[1]-min(ys))*step+step//2) for t in tiles]
        self.canvas.set_clip(viewport)
        if len(centers)>1:
            pg.draw.lines(self.canvas, GOLD, False, centers, max(2, step//8))
        for src, dst in ladders(g.board):
            ax, ay = centers[src]; bx, by = centers[dst]
            length = math.hypot(bx-ax, by-ay)
            nx, ny = -(by-ay)/length*step*.15, (bx-ax)/length*step*.15
            for sign in (-1, 1):
                pg.draw.line(self.canvas, GOLD, (ax+sign*nx, ay+sign*ny), (bx+sign*nx, by+sign*ny), 2)
            count = max(2, int(length/(step*.4)))
            for j in range(count+1):
                x, y = ax+(bx-ax)*j/count, ay+(by-ay)*j/count
                pg.draw.line(self.canvas, GOLD, (x-nx,y-ny), (x+nx,y+ny), 2)
        self.tile_rects = []
        hovered = None
        for i, (tile, (x,y)) in enumerate(zip(tiles, centers)):
            color, label = _tile_visual(tile.kind)
            if i == 0: color, label = (45, 100, 75), "출발"
            elif i == g.board.goal: color, label = (130, 65, 65), "도착"
            r = pg.Rect(x-step//2+1, y-step//2+1, step-2, step-2)
            self.tile_rects.append(r)
            if not viewport.colliderect(r): continue
            hover = viewport.collidepoint(mouse) and r.collidepoint(mouse)
            if hover: hovered = i
            self.box(r, color, GOLD if hover else "#81704e", 2)
            self.text(str(i), x, r.y+step//5, max(7,step//4), INK, center=True)
            self.text(label, x, y+step//8, max(7,step//4), INK, center=True, max_width=step-4)
            occupants = [j for j,p in enumerate(g.players) if p.pos == i]
            radius = max(1,step//10)
            for k,j in enumerate(occupants):
                px = x + (2*k-len(occupants)+1)*radius
                pg.draw.circle(self.canvas, COLORS[j%4], (px,r.bottom-radius-1), radius)
        self.canvas.set_clip(None)
        self.text("금색: 캐시  /  파랑: 이벤트  /  보라: 제단  /  갈색: 사다리", 66, 612, 16, GOLD)
        self.text("보드 위 휠: 이동 · Shift+휠: 가로 · +/-: 확대/축소 · Home: 현재 말", 66, 635, 15, MUTED)
        return hovered

    def draw_tooltip(self, idx: int, mouse: tuple[int, int]) -> None:
        kind = self.game.board.tiles[idx].kind
        if idx == 0:
            title, desc = "출발 지점 (START)", "모든 플레이어가 여정을 시작하는 칸입니다."
        elif idx == self.game.board.goal:
            title, desc = "도착 지점 (GOAL)", "이 칸에 도달하면 승리 조건이 판정됩니다."
        else:
            title, desc = _tile_tooltip(kind)

        font = self._font(16)
        box_w = 290
        wrapped = _wrap(font, desc, box_w - 28)
        box_h = 46 + len(wrapped) * 22
        tx = min(mouse[0] + 16, W - box_w - 24)
        ty = max(24, mouse[1] - box_h - 12)

        self.box((tx, ty, box_w, box_h), "#191824", GOLD, 8, 2)
        self.text(f"[{idx}번 칸] {title}", tx + 14, ty + 10, 17, GOLD, bold=True)
        cy = ty + 36
        for line in wrapped:
            self.text(line, tx + 14, cy, 16, INK)
            cy += 22
    def draw(self, mouse: tuple[int, int]) -> None:
        g = self.game
        for y in range(H):
            pg.draw.line(
                self.canvas, (21 + y * 5 // H, 23 - y * 6 // H, 37 - y * 5 // H), (0, y), (W, y)
            )
        pg.draw.rect(self.canvas, "#a88a50", (14, 14, W - 28, H - 28), 2, border_radius=10)
        self.text("WowDiceGame", W // 2, 53, 46, GOLD, True, True)
        self.text("T H E   D I V I N E   C O V E N A N T", W // 2, 100, 17, "#c5b18c", center=True)
        for x1, x2 in ((46, 480), (960, 1394)):
            pg.draw.line(self.canvas, "#a88a50", (x1, 109), (x2, 109), 2)

        hovered_tile = self.board(mouse)

        self.box((1042, 134, 360, 526), "#1e1c28", "#81704e", 9)
        self.heading("PLAYERS", 1070, 158, 22)
        for i, p in enumerate(g.players):
            y = 200 + i * 108
            active = i == g.current
            self.box(
                (1062, y, 320, 96),
                ["#293745", "#422a35", "#382f4c", "#443c2c"][i % 4] if active else "#282530",
                COLORS[i % 4] if active else "#514452",
                7,
            )
            pg.draw.circle(
                self.canvas, ["#426581", "#793e50", "#59477c", "#81703e"][i % 4], (1101, y + 46), 25
            )
            pg.draw.circle(self.canvas, COLORS[i % 4], (1101, y + 46), 25, 2)
            self.text(str(i + 1), 1101, y + 46, 25, INK, center=True)
            self.text(p.nickname, 1140, y + 9, 21, INK, max_width=230)
            self.text(f"{p.coins} CASH", 1140, y + 39, 18, GOLD)
            self.text(
                f"{p.pos}번 칸  /  {die_name(p.die.id)}", 1140, y + 65, 14, MUTED, max_width=230
            )

        self.box((38, 682, 254, 242), "#1e1c28", "#81704e", 9)
        self.heading("운명의 주사위", 62, 702, 22)
        face = self.visual_rng.randint(1, 6) if pg.time.get_ticks() < self.roll_until else self.face
        self.box((108, 746, 114, 114), "#51446e", "#d7bf8a", 15)
        pg.draw.rect(self.canvas, "#a995c2", (114, 752, 102, 102), 1, border_radius=11)
        spots = {
            1: [(0, 0)],
            2: [(-1, -1), (1, 1)],
            3: [(-1, -1), (0, 0), (1, 1)],
            4: [(-1, -1), (1, -1), (-1, 1), (1, 1)],
            5: [(-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)],
            6: [(-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)],
        }
        for dx, dy in spots.get(face, []):
            pg.draw.circle(self.canvas, "#f0dfb4", (165 + dx * 29, 803 + dy * 29), 8)
        if face not in spots:
            self.text(str(face) if face else "–", 165, 803, 40, INK, True, True)
        self.text(
            f"이동값: {self.value}" if self.value is not None else "대기",
            165,
            894,
            18,
            MUTED,
            center=True,
        )

        self.box((312, 682, 708, 242), "#1e1c28", "#81704e", 9)
        self.heading("YOUR DESTINY", 340, 702, 22)
        actions = (
            []
            if self.waiting or self.error or pg.time.get_ticks() < max(self.roll_until, self.salomon_until)
            else g.legal_actions(self.net.my_pid)
        )
        self.buttons = []
        self.offset = min(self.offset, max(0, len(actions) - 6))
        if not actions:
            status = self.error or (
                "게임 종료"
                if g.winner
                else "행동 동기화 대기 중"
                if self.waiting
                else "주사위 굴리는 중"
                if pg.time.get_ticks() < self.roll_until
                else f"{g.current_player().nickname}님의 차례"
            )
            self.text(status, 666, 808, 22, MUTED, center=True, max_width=650)
        for i, a in enumerate(actions[self.offset : self.offset + 6]):
            r = pg.Rect(338 + (i % 2) * 332, 744 + (i // 2) * 54, 316, 46)
            primary = isinstance(a, RollDice)
            hover = r.collidepoint(mouse)
            self.box(
                r,
                ("#d6bb7e" if hover else "#b59a61")
                if primary
                else ("#40374e" if hover else "#2d293a"),
                "#e8d29b" if primary else "#756486",
                6,
            )
            self.text(
                action_label(g, a),
                r.centerx,
                r.centery,
                18,
                BG if primary else INK,
                True,
                True,
                max_width=300,
            )
            self.buttons.append((r, a))
        if len(actions) > 6:
            self.text("스크롤하여 다른 행동 보기", 340, 906, 13, MUTED)

        self.box((1042, 682, 360, 242), "#1e1c28", "#81704e", 9)
        self.heading("CHRONICLE", 1070, 702, 22)
        for i, msg in enumerate(self.messages[-5:]):
            self.text(msg, 1070, 745 + i * 28, 16, MUTED, max_width=310)
        pg.draw.line(self.canvas, "#514452", (1070, 891), (1374, 891))
        self.text("운명의 기록", 1070, 899, 14, GOLD)

        if hovered_tile is not None and not g.winner and pg.time.get_ticks() >= self.salomon_until:
            self.draw_tooltip(hovered_tile, mouse)

        if pg.time.get_ticks() < self.salomon_until:
            shade = pg.Surface((W, H), pg.SRCALPHA)
            shade.fill((10, 8, 16, 155))
            self.canvas.blit(shade, (0, 0))
            self.box((320, 400, 800, 160), "#24201c", "#ebd7a5", 14, 3)
            self.text("★  SALOMON'S DECREE  ★", W // 2, 448, 30, "#f5dc96", True, True)
            self.text(self.salomon_msg, W // 2, 505, 22, INK, center=True, max_width=740)

        if g.winner:
            shade = pg.Surface((W, H), pg.SRCALPHA)
            shade.fill((5, 8, 18, 190))
            self.canvas.blit(shade, (0, 0))
            self.box((420, 330, 600, 300), "#25243e", GOLD, 24)
            winner = next(p.nickname for p in g.players if p.pid == g.winner)
            self.text("VICTORY", 720, 400, 55, GOLD, True, True)
            self.text(winner, 720, 485, 34, INK, True, True, max_width=550)
            self.text("운명의 길을 완주했습니다. / ESC 닫기", 720, 558, 19, MUTED, center=True)

    def run(self) -> None:
        try:
            running = True
            while running:
                if not self.error and not self.game.winner:
                    try:
                        received = self.net.receive()
                        local_pid = self.net.my_pid
                        for action in received:
                            try:
                                self.game.apply(action)
                            except IllegalAction:
                                pass
                        if any(action.pid == local_pid for action in received):
                            self.waiting = False
                    except (OSError, EOFError):
                        self.error = "연결이 끊겼습니다. ESC로 종료하세요."
                self.collect_logs()
                w, h = self.window.get_size()
                scale = min(w / W, h / H)
                dw, dh = max(1, int(W * scale)), max(1, int(H * scale))
                ox, oy = (w - dw) // 2, (h - dh) // 2

                def logical(
                    pos: tuple[int, int], ox: int = ox, oy: int = oy, scale: float = scale
                ) -> tuple[int, int]:
                    return int((pos[0] - ox) / scale), int((pos[1] - oy) / scale)

                self.draw(logical(pg.mouse.get_pos()))
                for event in pg.event.get():
                    if event.type == pg.QUIT or (
                        event.type == pg.KEYDOWN and event.key == pg.K_ESCAPE
                    ):
                        running = False
                    elif event.type == pg.MOUSEWHEEL:
                        if pg.Rect(54, 195, 950, 410).collidepoint(logical(pg.mouse.get_pos())):
                            self.follow = False
                            if pg.key.get_mods() & pg.KMOD_SHIFT:
                                self.pan_x -= event.y * 90
                            else:
                                self.pan_y -= event.y * 90
                        else:
                            self.offset = max(0, self.offset - event.y)
                    elif event.type == pg.KEYDOWN and event.key in (pg.K_PLUS, pg.K_EQUALS, pg.K_MINUS, pg.K_HOME):
                        if event.key == pg.K_HOME:
                            self.follow = True
                        else:
                            self.zoom = max(0.4, min(2.5, self.zoom * (0.8 if event.key == pg.K_MINUS else 1.25)))
                    elif (
                        event.type == pg.MOUSEBUTTONDOWN
                        and event.button == 1
                        and not self.waiting
                        and not self.error
                        and pg.time.get_ticks() >= self.salomon_until
                        and not self.game.winner
                    ):
                        for rect, action in self.buttons:
                            if rect.collidepoint(
                                logical(event.pos)
                            ) and action in self.game.legal_actions(self.net.my_pid):
                                try:
                                    self.net.send(action)
                                    self.waiting = True
                                except (OSError, EOFError):
                                    self.error = "연결이 끊겼습니다. ESC로 종료하세요."
                                break
                self.window.fill(BG)
                self.window.blit(pg.transform.smoothscale(self.canvas, (dw, dh)), (ox, oy))
                pg.display.flip()
                self.clock.tick(60)
        finally:
            pg.quit()


def run_screen(game: Game, net: Transport) -> None:
    """Display an existing game using its existing host/guest transport.

    Call from the main thread after game and network initialization.
    Returns when the window is closed.
    """
    Screen(game, net).run()
