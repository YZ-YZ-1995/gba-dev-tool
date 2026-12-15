"""Fixed-size trainer parties from the fingerprinted next108 battle tables.

Follow scripts/audit_next108_trainers.py for descriptor validation. The
trainer directory and individual-value fields are never granted for editing.
The active reader at 0x385E8 branches to 0x1F04E80. Its helper reads level
and species at 0x1F04C88 / 0x1F04C9E and the held item at 0x1F04DD8. Both
custom-move formats read four halfwords starting at +8 (0x1F04CCE), unlike
the stock, superseded path at 0x3881C.
"""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from struct import pack, unpack_from

from .adapters import decode_text
from .item_addition import ITEM_STRIDE, SANITIZER, TABLE_REFERENCES
from .native_next102_items import ITEM_REFERENCES
from .native_trainer_integrity import TABLES, TRAINER_ROOT
from .rom import GBA_BASE
from .rom_profiles import NEXT108_SHA256


_, _DIRECTORY, _LENGTH, _ = next(row for row in TABLES if row[0] == TRAINER_ROOT)
_LAYOUT = ((TRAINER_ROOT, TRAINER_ROOT + 4), (_DIRECTORY, _DIRECTORY + _LENGTH),
           (0x385E8, 0x385F0), (0x1F04A88, 0x1F04E04), (0x1F04E80, 0x1F04EBC),
           (0x1D00210, 0x1D00214), (0x1D53DAC, 0x1D53DB0), (SANITIZER, SANITIZER + 24))


def _word(rom, at):
    return unpack_from("<I", rom, at)[0]


def _limits(rom):
    return dict(species=_word(rom, 0x1D00210), moves=_word(rom, 0x1D53DAC) + 1,
                items=_word(rom, SANITIZER + 20) + 1)


@dataclass(frozen=True)
class _Team:
    trainer: int
    start: int
    end: int
    flags: int
    shared: tuple[int, ...]
    conflict: bool

    @property
    def slots(self):
        return range(self.start, self.end, 16 if self.flags & 1 else 8)

    def summary(self, rom):
        at = _DIRECTORY + self.trainer * 40
        name = decode_text(rom[at + 4:at + 16]).strip()
        art = rom[at + 3]
        return dict(key=f"trainer:{self.trainer}", trainerId=self.trainer, count=len(self.slots),
                    name=f"{self.trainer:04d} · {name or '未署名'}", group="双打" if rom[at + 24] else "普通",
                    editable=not self.conflict, artKey=f"front:{art}" if art < 250 else None)

    def member(self, rom, at):
        level, species, item = unpack_from("<3H", rom, at + 2)
        moves = list(unpack_from("<4H", rom, at + 8)) if self.flags & 1 else None
        return dict(level=level, species=species, item=item if self.flags & 2 else None,
                    itemLocked=at + 6 in ITEM_REFERENCES, moves=moves)

    def regions(self):
        if self.conflict:
            return
        for at in self.slots:
            yield at + 2, at + 6
            if self.flags & 2 and at + 6 not in ITEM_REFERENCES:
                yield at + 6, at + 8
            if self.flags & 1:
                yield at + 8, at + 16


@lru_cache(maxsize=1)
def _index(reference):
    if sha256(reference).hexdigest() != NEXT108_SHA256:
        raise ValueError("队伍编辑需要已核验的 next108 标准工程。")
    limits = _limits(reference)
    trainers = {}
    owners = defaultdict(list)
    for trainer, at in enumerate(range(_DIRECTORY, _DIRECTORY + _LENGTH, 40)):
        flags, count = reference[at], reference[at + 32]
        if flags > 3 or not 1 <= count <= 6 or 255 not in reference[at + 4:at + 16]:
            continue
        stride = 16 if flags & 1 else 8
        start = _word(reference, at + 36) - GBA_BASE
        end = start + count * stride
        if start % 4 or not 0 <= start < end <= len(reference):
            continue
        owners[start, end, flags].append(trainer)
        for slot in range(start, end, stride):
            level, species, item = unpack_from("<3H", reference, slot + 2)
            if (not 1 <= level <= 100 or not 0 < species < limits["species"]
                    or flags & 2 and item >= limits["items"]
                    or flags & 1 and max(unpack_from("<4H", reference, slot + 8)) >= limits["moves"]):
                break
        else:
            trainers[trainer] = start, end, flags

    # Reject partial aliases, including pointers on malformed trainers. Only
    # exact aliases of the same format may intentionally edit the same bytes.
    conflicts = set()
    previous = []
    for span in sorted(owners):
        previous = [other for other in previous if other[1] > span[0]]
        if previous:
            conflicts.update(previous)
            conflicts.add(span)
        previous.append(span)
    teams = {f"trainer:{number}": _Team(number, *span, tuple(owners[span]), span in conflicts)
             for number, span in trainers.items()}
    items = _word(reference, TABLE_REFERENCES[1]) - GBA_BASE
    reserved = {377}
    for ident in range(1, limits["items"]):
        start = items + ident * ITEM_STRIDE
        name = decode_text(reference[start:start + 14]).strip(" -—?？")
        if not name or name == "New Item":
            reserved.add(ident)
    return teams, reserved


def regions(checkpoint):
    teams, _ = _index(bytes(checkpoint))
    return sorted({span for team in teams.values() for span in team.regions()})


def _checked(rom, reference):
    if reference is None:
        reference = rom
    teams, reserved = _index(bytes(reference))
    if len(rom) != len(reference) or any(rom[a:b] != reference[a:b] for a, b in _LAYOUT):
        raise ValueError("训练家资料目录或编号上限已变化，请重新核对工程。")
    return teams, reserved


def catalog(rom, *, reference=None):
    teams, _ = _checked(rom, reference)
    return [team.summary(rom) for team in teams.values()]


def _lookup(rom, key, reference):
    teams, reserved = _checked(rom, reference)
    if not isinstance(key, str) or key not in teams:
        raise ValueError("找不到此训练家的有效队伍。")
    return teams[key], reserved


def detail(rom, key, *, reference=None):
    team, _ = _lookup(rom, key, reference)
    members = [team.member(rom, at) for at in team.slots]
    notes = []
    if team.conflict:
        notes.append("此队伍与其他队伍的存储区域部分重叠，仅可预览。")
    if len(team.shared) > 1:
        notes.append("修改将同步影响训练家 " + "、".join(map(str, team.shared)) + "。")
    if any(row["itemLocked"] for row in members):
        notes.append("已锁定工程验证所需的携带道具。")
    return dict(**team.summary(rom), offset=team.start, hasItems=bool(team.flags & 2),
                hasMoves=bool(team.flags & 1), notice="".join(notes), members=members)


def _number(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label}需要 {low}–{high} 之间的整数。")
    return value


def edits(rom, key, payload, *, reference=None, limits=None):
    team, reserved = _lookup(rom, key, reference)
    if team.conflict:
        raise ValueError("此队伍与其他队伍部分重叠，不能修改。")
    members = payload.get("members") if isinstance(payload, dict) else None
    if not isinstance(members, list) or len(members) != len(team.slots):
        raise ValueError("不能改变队伍成员数量。")
    bounds = _limits(rom)
    if limits is not None:
        bounds = {k: min(v, limits[k]) for k, v in bounds.items()}

    changes = []
    for index, (at, row) in enumerate(zip(team.slots, members), 1):
        if not isinstance(row, dict):
            raise ValueError("队伍成员格式错误。")
        old = team.member(rom, at)
        label = f"第 {index} 位成员的"
        level = _number(row.get("level"), 1, 100, label + "等级")
        species = _number(row.get("species"), 1, bounds["species"] - 1, label + "物种编号")
        if species != old["species"] and species in (412, 1199):
            raise ValueError(label + "物种编号为保留槽或素材异常。")
        if level != old["level"] or species != old["species"]:
            changes.append((at + 2, pack("<HH", level, species)))
        item, moves = row.get("item"), row.get("moves")
        if team.flags & 2:
            _number(item, 0, bounds["items"] - 1, label + "道具编号")
            if item != old["item"]:
                if old["itemLocked"] or item in reserved:
                    raise ValueError(label + "携带道具已锁定或编号已保留。")
                changes.append((at + 6, pack("<H", item)))
        elif item is not None:
            raise ValueError("此队伍没有可编辑的携带道具栏。")
        if team.flags & 1:
            if not isinstance(moves, list) or len(moves) != 4:
                raise ValueError(label + "自定义招式需要四个栏位。")
            for value in moves:
                _number(value, 0, bounds["moves"] - 1, label + "招式编号")
            if moves != old["moves"]:
                if not any(moves):
                    raise ValueError(label + "自定义招式不能全部为空。")
                changes.append((at + 8, pack("<4H", *moves)))
        elif moves is not None:
            raise ValueError("此队伍使用默认招式，不能直接改写。")
    return changes
