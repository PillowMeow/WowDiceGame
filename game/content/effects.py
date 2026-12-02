"""효과 모음

이런 식으로 새 효과를 만들고 싶으면 Effect를 상속해서 필요한 함수만 오버라이딩하면 됩니당
만든 효과는 content/dice.py의 주사위 함수 안에서 쓰면 됨 (따로 등록할 필요 없음)

구성
1) 예시 효과 (CoinOnEven, Boost)
2) 신의 달란트 7종
3) 악마의 달란트 7종
4) 살로몬의 달란트
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from game.core.effect import Effect
from game.core.rng import Rng
from game.core.state import Phase

if TYPE_CHECKING:
    from game.core.game import Game
    from game.core.state import Player


# ── 공용 도우미 ──


def others(g: Game, owner: Player) -> list[Player]:
    """owner를 뺀 나머지 플레이어 (턴 순서대로)"""
    return [p for p in g.players if p.pid != owner.pid]


def find_player(g: Game, pid: str | int | None) -> Player:
    for p in g.players:
        if p.pid == pid:
            return p
    raise ValueError(f"없는 플레이어: {pid!r}")


def transfer(g: Game, src: Player, dst: Player, amount: int) -> int:
    """src → dst로 캐시를 옮긴다. src가 가진 만큼만 옮겨지고, 실제로 옮긴 양을 반환"""
    n = min(src.coins, amount)
    if n > 0:
        g.add_coins(src, -n)
        g.add_coins(dst, n)
    return n


def is_god_die(die_id: str) -> bool:
    return die_id.startswith("god_")


def is_demon_die(die_id: str) -> bool:
    return die_id.startswith("demon_")


# ── 1) 예시 효과 ──


class CoinOnEven(Effect):
    """패시브 // 짝수가 나오면 코인 amount만큼 얻음"""

    id = "core:coin_on_even"
    name = "짝수 보너스"
    desc = "짝수가 나오면 코인을 얻는다"

    def modify_roll(self, g: Game, owner: Player, value: int) -> int:
        if value % 2 == 0:
            g.add_coins(owner, self.int_param("amount"))
        return value


class Boost(Effect):
    """액티브 // 턴당 1회 제한으로 코인 cost를 내고 다음 굴림 amount 증가"""

    id = "core:boost"
    name = "부스트"
    desc = "턴당 1회, 코인을 내고 다음 굴림의 눈금 수를 늘린다"

    def on_turn_start(self, g: Game, owner: Player) -> None:
        self.state["used"] = 0  # armed는 다음 굴림까지 유지

    def targets(self, g: Game, owner: Player) -> list[str | int | None]:
        if self.state.get("used", 0) == 0 and owner.coins >= self.int_param("cost"):
            return [None]
        return []

    def use(self, g: Game, owner: Player, target: str | int | None) -> None:
        g.add_coins(owner, -self.int_param("cost"))
        self.state["used"] = 1
        self.state["armed"] = 1

    def modify_roll(self, g: Game, owner: Player, value: int) -> int:
        if self.state.get("armed", 0):
            self.state["armed"] = 0
            return value + self.int_param("amount")
        return value


# ── 2) 신의 달란트 ──


class Radiance(Effect):
    """아우렐(빛) // 광휘. 패시브
    지나치는 캐시 칸(wdc:cash_*)에 숨겨진 보상을 밝혀 bonus만큼 얻는다."""

    id = "wdc:radiance"
    name = "광휘"
    desc = "지나치는 캐시 칸의 숨겨진 보상을 밝혀 캐시를 얻는다"

    def on_pass(self, g: Game, owner: Player, tile: int) -> None:
        if g.board.tiles[tile].kind.startswith("wdc:cash_"):
            g.add_log("talent", owner, talent=self.id)
            g.add_coins(owner, self.int_param("bonus"))


class Prophecy(Effect):
    """셀레네아(달) // 예언. 액티브, 턴당 1회, 굴리기 전에만
    다음 굴림에서 나올 면을 미리 본다. 로그 kind="prophecy", data: face
    (예언 뒤에 다른 효과가 난수를 쓰면 빗나갈 수도 있다)"""

    id = "wdc:prophecy"
    name = "예언"
    desc = "다음 굴림에 나올 눈을 미리 본다"

    def on_turn_start(self, g: Game, owner: Player) -> None:
        self.state["used"] = 0

    def targets(self, g: Game, owner: Player) -> list[str | int | None]:
        if g.phase == Phase.ROLL and self.state.get("used", 0) == 0:
            return [None]
        return []

    def use(self, g: Game, owner: Player, target: str | int | None) -> None:
        self.state["used"] = 1
        peek = Rng(g.rng.state)  # 복사본으로만 굴려본다. g.rng는 건드리지 않음
        sides = owner.die.sides
        g.add_log("prophecy", owner, face=sides[peek.randbelow(len(sides))].value)


class Regeneration(Effect):
    """에르디온(생명) // 재생. 패시브
    턴 시작 시 캐시가 threshold 미만이면 amount 회복"""

    id = "wdc:regeneration"
    name = "재생"
    desc = "턴 시작 시 캐시가 적으면 회복한다"

    def on_turn_start(self, g: Game, owner: Player) -> None:
        if owner.coins < self.int_param("threshold"):
            g.add_log("talent", owner, talent=self.id)
            g.add_coins(owner, self.int_param("amount"))


class TimeRewind(Effect):
    """크로노스(시간) // 시간 역행. 패시브, 게임당 charges회
    굴림이 below 미만이면 시간을 되돌려 다시 굴린다."""

    id = "wdc:time_rewind"
    name = "시간 역행"
    desc = "낮은 눈이 나오면 시간을 되돌려 다시 굴린다 (횟수 제한)"

    def modify_roll(self, g: Game, owner: Player, value: int) -> int:
        spent = self.state.get("spent", 0)
        if value < self.int_param("below") and spent < self.int_param("charges"):
            self.state["spent"] = spent + 1
            new = g.rng.choice(owner.die.sides).value
            g.add_log("time_rewind", owner, before=value, after=new)
            return new
        return value


class Insight(Effect):
    """아테리온(지혜) // 통찰. 패시브
    선두와 gap칸 이상 떨어져 있으면 지름길을 꿰뚫어 굴림 +bonus"""

    id = "wdc:insight"
    name = "통찰"
    desc = "선두와 멀리 떨어져 있으면 굴림이 늘어난다"

    def modify_roll(self, g: Game, owner: Player, value: int) -> int:
        lead = max((p.pos for p in others(g, owner)), default=owner.pos)
        if lead - owner.pos >= self.int_param("gap"):
            g.add_log("talent", owner, talent=self.id)
            return value + self.int_param("bonus")
        return value


class Judgment(Effect):
    """베르디스(정의) // 심판. 액티브, 턴당 1회
    나보다 캐시가 많은 상대에게서 격차의 절반(최대 cap)을 가져온다."""

    id = "wdc:judgment"
    name = "심판"
    desc = "나보다 부유한 상대에게서 격차의 절반을 가져온다"

    def on_turn_start(self, g: Game, owner: Player) -> None:
        self.state["used"] = 0

    def targets(self, g: Game, owner: Player) -> list[str | int | None]:
        if self.state.get("used", 0):
            return []
        return [p.pid for p in others(g, owner) if p.coins > owner.coins]

    def use(self, g: Game, owner: Player, target: str | int | None) -> None:
        self.state["used"] = 1
        victim = find_player(g, target)
        gap = victim.coins - owner.coins
        transfer(g, victim, owner, min(gap // 2, self.int_param("cap")))


class FateRewrite(Effect):
    """루미엘(운명) // 운명 개변. 면 효과로 쓴다
    이 면이 나오면 결과를 to로 바꾼다. 예: Side(1, [FateRewrite(to=6)])"""

    id = "wdc:fate_rewrite"
    name = "운명 개변"
    desc = "정해진 결과를 바꾼다"

    def modify_roll(self, g: Game, owner: Player, value: int) -> int:
        new = self.int_param("to")
        g.add_log("fate_rewrite", owner, before=value, after=new)
        return new


# ── 3) 악마의 달란트 ──


class Plunder(Effect):
    """말제크(탐욕) // 약탈. 액티브, 턴당 1회
    상대 한 명의 캐시를 amount만큼 빼앗는다."""

    id = "wdc:plunder"
    name = "약탈"
    desc = "상대의 캐시를 빼앗는다"

    def on_turn_start(self, g: Game, owner: Player) -> None:
        self.state["used"] = 0

    def targets(self, g: Game, owner: Player) -> list[str | int | None]:
        if self.state.get("used", 0):
            return []
        return [p.pid for p in others(g, owner) if p.coins > 0]

    def use(self, g: Game, owner: Player, target: str | int | None) -> None:
        self.state["used"] = 1
        transfer(g, find_player(g, target), owner, self.int_param("amount"))


class Illusion(Effect):
    """벨로스(기만) // 환영. 패시브
    주사위 눈은 가짜다. 처음 굴릴 때 1~6 각 면이 실제로 몇 칸인지 몰래 정해진다
    (1,3,4,5,6,7을 섞어서 배정, 게임 내내 유지). 상대는 눈만 보고 속는다."""

    id = "wdc:illusion"
    name = "환영"
    desc = "주사위 눈과 실제 이동 칸 수가 다르다"

    _HIDDEN = (1, 3, 4, 5, 6, 7)

    def modify_roll(self, g: Game, owner: Player, value: int) -> int:
        if not self.state.get("ready", 0):
            vals = list(self._HIDDEN)
            for i in range(len(vals) - 1, 0, -1):  # g.rng로 셔플
                j = g.rng.randbelow(i + 1)
                vals[i], vals[j] = vals[j], vals[i]
            for face, v in enumerate(vals, start=1):
                self.state[f"face{face}"] = v
            self.state["ready"] = 1
        if 1 <= value <= 6:
            return self.state[f"face{value}"]
        return value


class Wrath(Effect):
    """라그나르(분노) // 격노. 패시브
    지나치거나 멈춘 칸에 있는 상대는 불꽃에 휩싸여 캐시 burn을 잃는다."""

    id = "wdc:wrath"
    name = "격노"
    desc = "지나치거나 멈춘 칸의 상대가 캐시를 잃는다"

    def _burn(self, g: Game, owner: Player, tile: int) -> None:
        for p in others(g, owner):
            if p.pos == tile and p.coins > 0:
                g.add_log("talent", owner, talent=self.id, victim=p.pid)
                g.add_coins(p, -self.int_param("burn"))

    def on_pass(self, g: Game, owner: Player, tile: int) -> None:
        self._burn(g, owner, tile)

    def on_land(self, g: Game, owner: Player, tile: int) -> None:
        self._burn(g, owner, tile)


class Mimicry(Effect):
    """세르펜(질투) // 모방. 액티브, 턴당 1회, 굴리기 전에만, 비용 cost
    상대 한 명의 주사위를 복제해서 다음 굴림을 그 주사위로 굴린다 (면 효과는 빼고 눈만)."""

    id = "wdc:mimicry"
    name = "모방"
    desc = "다음 굴림을 상대의 주사위로 굴린다"

    def on_turn_start(self, g: Game, owner: Player) -> None:
        self.state["used"] = 0

    def targets(self, g: Game, owner: Player) -> list[str | int | None]:
        if (
            g.phase != Phase.ROLL
            or self.state.get("used", 0)
            or owner.coins < self.int_param("cost")
        ):
            return []
        return [p.pid for p in others(g, owner) if p.die.id != owner.die.id]

    def use(self, g: Game, owner: Player, target: str | int | None) -> None:
        self.state["used"] = 1
        g.add_coins(owner, -self.int_param("cost"))
        self.state["copy_from"] = g.players.index(find_player(g, target)) + 1  # 0 = 없음

    def modify_roll(self, g: Game, owner: Player, value: int) -> int:
        idx = self.state.get("copy_from", 0)
        if idx:
            self.state["copy_from"] = 0
            src = g.players[idx - 1]
            new = g.rng.choice(src.die.sides).value
            g.add_log("mimicry", owner, source=src.pid, before=value, after=new)
            return new
        return value


class Erosion(Effect):
    """모르가스(절망) // 침식. 패시브
    내 턴이 끝날 때 캐시가 가장 많은 상대의 캐시를 percent% 침식시킨다."""

    id = "wdc:erosion"
    name = "침식"
    desc = "턴 종료 시 가장 부유한 상대의 캐시를 깎는다"

    def on_turn_end(self, g: Game, owner: Player) -> None:
        rivals = others(g, owner)
        if not rivals:
            return
        richest = max(rivals, key=lambda p: p.coins)
        loss = richest.coins * self.int_param("percent") // 100
        if loss > 0:
            g.add_log("talent", owner, talent=self.id, victim=richest.pid)
            g.add_coins(richest, -loss)


class Domination(Effect):
    """아자벨(오만) // 지배. 패시브
    내가 멈춘 칸에 있는 상대는 무릎 꿇고 toll만큼 바친다."""

    id = "wdc:domination"
    name = "지배"
    desc = "멈춘 칸에 있는 상대에게서 통행료를 받는다"

    def on_land(self, g: Game, owner: Player, tile: int) -> None:
        for p in others(g, owner):
            if p.pos == tile:
                g.add_log("talent", owner, talent=self.id, victim=p.pid)
                transfer(g, p, owner, self.int_param("toll"))


class Oblivion(Effect):
    """네크로스(죽음) // 망각. 액티브, 게임당 1회, 비용 cost
    상대의 주사위를 기본 주사위로 되돌려 모든 효과를 지운다."""

    id = "wdc:oblivion"
    name = "망각"
    desc = "게임당 1회, 상대의 주사위를 기본 주사위로 되돌린다"

    def targets(self, g: Game, owner: Player) -> list[str | int | None]:
        if self.state.get("spent", 0) or owner.coins < self.int_param("cost"):
            return []
        return [p.pid for p in others(g, owner) if p.die.id != "basic_d6"]

    def use(self, g: Game, owner: Player, target: str | int | None) -> None:
        self.state["spent"] = 1
        g.add_coins(owner, -self.int_param("cost"))
        g.replace_die(find_player(g, target), "basic_d6")


# ── 4) 살로몬의 달란트 ──


class AbsoluteCommand(Effect):
    """살로몬 // 절대 명령. 액티브, 턴당 1회, 비용 cost
    악마 주사위를 가진 상대의 악마를 봉인한다 (그 주사위를 기본 주사위로)."""

    id = "wdc:absolute_command"
    name = "절대 명령"
    desc = "악마 주사위를 가진 상대의 악마를 봉인한다"

    def on_turn_start(self, g: Game, owner: Player) -> None:
        self.state["used"] = 0

    def targets(self, g: Game, owner: Player) -> list[str | int | None]:
        if self.state.get("used", 0) or owner.coins < self.int_param("cost"):
            return []
        return [p.pid for p in others(g, owner) if is_demon_die(p.die.id)]

    def use(self, g: Game, owner: Player, target: str | int | None) -> None:
        self.state["used"] = 1
        g.add_coins(owner, -self.int_param("cost"))
        g.replace_die(find_player(g, target), "basic_d6")


class Covenant(Effect):
    """살로몬 // 계약. 패시브
    턴 시작 시 신이나 악마의 주사위를 가진 상대마다 tribute만큼 조공을 받는다."""

    id = "wdc:covenant"
    name = "계약"
    desc = "신·악마 주사위를 가진 상대에게서 매 턴 조공을 받는다"

    def on_turn_start(self, g: Game, owner: Player) -> None:
        for p in others(g, owner):
            if is_god_die(p.die.id) or is_demon_die(p.die.id):
                transfer(g, p, owner, self.int_param("tribute"))
