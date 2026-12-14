"""Allocate attribute growth from the original profile and verify each PES rating."""

from collections import defaultdict
from statistics import median

from fl27.players import bits
from fl27.studio import rerate
from fl27.vendor.rating import _ABILITY_WEIGHTS

_GK_PRIMARY_INDICES = (20, 24, 21, 22, 23)
_GK_SECONDARY_INDICES = (13, 14)
_GK_WEIGHTS: dict[int, float] = {
    20: 0.25,
    24: 0.25,
    21: 0.16,
    22: 0.16,
    23: 0.16,
    13: 0.11,
    14: 0.11,
}

_STYLE_MODIFIERS: dict[int, dict[int, float]] = {
    1: {0: 1.35, 6: 1.35, 10: 2.60, 11: 2.80, 12: 2.00},
    2: {0: 1.45, 16: 1.50, 11: 2.60, 10: 2.30, 3: 1.60, 2: 1.35},
    3: {6: 1.40, 0: 1.35, 3: 2.40, 14: 1.75, 7: 3.00, 12: 2.20},
    4: {14: 2.40, 7: 5.20, 13: 4.50, 1: 1.20, 6: 1.15, 0: 1.15},
    5: {1: 1.40, 4: 1.45, 5: 1.35, 3: 1.50, 2: 1.25, 0: 1.20},
    6: {10: 1.40, 11: 1.40, 2: 1.35, 6: 1.45, 0: 1.25, 9: 1.50},
    7: {2: 1.40, 3: 1.60, 1: 1.30, 6: 1.40, 11: 1.30, 4: 1.40},
    8: {5: 1.65, 9: 2.20, 10: 1.25, 11: 1.25, 16: 1.25, 1: 1.20},
    9: {1: 1.45, 4: 1.50, 5: 1.40, 3: 1.65, 9: 1.60, 10: 0.55, 16: 0.55},
    10: {0: 1.50, 11: 1.60, 10: 1.45, 6: 1.40, 16: 1.40, 2: 1.20},
    11: {16: 1.55, 4: 1.25, 1: 1.20, 17: 2.20, 18: 2.20, 10: 1.50, 0: 1.30},
    12: {18: 4.50, 17: 2.60, 14: 1.75, 19: 4.00, 16: 1.35, 9: 0.25, 2: 0.40},
    13: {4: 1.50, 5: 1.45, 1: 1.35, 3: 1.60, 17: 1.40, 9: 0.45},
    14: {17: 2.80, 18: 4.60, 14: 1.70, 13: 1.80, 4: 1.15, 9: 0.20, 2: 0.35},
    15: {10: 1.35, 11: 1.35, 5: 1.35, 2: 1.35, 0: 1.60, 16: 1.25, 1: 1.20},
    16: {0: 2.00, 2: 1.45, 1: 1.40, 3: 1.60, 11: 1.30, 16: 1.20},
    17: {17: 1.60, 18: 1.85, 14: 1.65, 13: 1.40, 19: 1.50, 2: 0.45, 0: 0.40},
    18: {17: 1.35, 4: 1.50, 5: 1.45, 1: 1.35, 18: 1.20, 7: 1.15, 14: 1.15},
    19: {17: 1.25, 7: 1.35, 13: 1.30, 14: 1.30, 0: 1.60, 18: 1.20},
    20: {20: 1.30, 23: 1.35, 24: 1.20, 22: 1.25, 21: 1.10},
    21: {20: 1.35, 21: 1.35, 24: 1.30, 23: 1.20, 22: 1.15},
}


def position_relevant_weights(position: int) -> dict[int, float]:
    """Return {stat_index: weight} strictly for attributes with weight > 0 at `position`."""
    if position == 0:
        return dict(_GK_WEIGHTS)
    return {i: w for i, w in enumerate(_ABILITY_WEIGHTS[position]) if w > 0.0}


def _peer_growth_factors(
    position: int,
    style: int,
    initial_ovr: int,
    target_ovr: int,
    direction: int,
    eligible_indices: list[int],
    roster,
) -> dict[int, float]:
    """Measure peer attribute progression across OVR bands for `(position, style)`."""
    peers = [p for p in roster if p.rating.registered_position == position]
    if len(peers) < 8:
        return {i: 1.0 for i in eligible_indices}

    same_style = [p for p in peers if bits(p.record, 274, 5) == style]
    if (
        len(same_style) >= 24
        and min(p.rating.overall for p in same_style)
        <= target_ovr
        <= max(p.rating.overall for p in same_style)
    ):
        peers = same_style

    bins: dict[int, list[tuple[int, ...]]] = defaultdict(list)
    for peer in peers:
        bins[peer.rating.overall].append(peer.rating.abilities + peer.rating.goalkeeping)

    def band_medians(score: int) -> tuple[float, ...] | None:
        rows: list[tuple[int, ...]] = []
        for band in sorted(bins, key=lambda r: (abs(r - score), r)):
            rows.extend(bins[band])
            if len(rows) >= 20:
                break
        return tuple(median(col) for col in zip(*rows)) if rows else None

    start_med = band_medians(initial_ovr)
    end_med = band_medians(target_ovr)
    if start_med is None or end_med is None:
        return {i: 1.0 for i in eligible_indices}

    gains = {i: max(0.0, direction * (end_med[i] - start_med[i])) for i in eligible_indices}
    peak = max(gains.values(), default=0.0)
    if peak <= 0.0:
        return {i: 1.0 for i in eligible_indices}
    return {i: 0.85 + 0.30 * (gains[i] / peak) for i in eligible_indices}


def _weighted_sum(profile, values: list[int], position: int) -> float:
    if position == 0:
        reach_aw = (values[20] + values[24]) // 2
        handling = (values[21] + values[22] + values[23]) // 3
        total = (reach_aw - 25) * 0.5 + (handling - 25) * 0.48
    else:
        total = 0.0
    for val, w in zip(values[:20], _ABILITY_WEIGHTS[position]):
        total += (val - 25) * w
    return total


def _try_boundary_rebalance(
    profile,
    working: list[int],
    origin: tuple[int, ...],
    active_pool: list[int],
    raw_weights: dict[int, float],
    direction: int,
    endpoint: int,
    target: int,
) -> int | None:
    """Resolve 2-OVR curve jumps by trading already-added points across relevant weights."""
    pos = profile.registered_position
    snapshot = list(working)

    trial = list(snapshot)
    for _ in range(12):
        up = [i for i in active_pool if trial[i] != endpoint]
        rev = [j for j in active_pool if trial[j] != origin[j]]
        if not up or not rev:
            break
        best_i = max(up, key=lambda i: (raw_weights[i], -abs(trial[i] - origin[i]), -i))
        best_j = min(rev, key=lambda j: (raw_weights[j], -abs(trial[j] - origin[j]), j))
        if raw_weights[best_i] <= raw_weights[best_j]:
            break
        trial[best_i] += direction
        trial[best_j] -= direction
        score = rerate(profile, trial).overall
        if score == target:
            working[:] = trial
            return score
        if direction * (score - target) > 0:
            break

    trial = list(snapshot)
    low_candidates = sorted(
        (i for i in active_pool if trial[i] != endpoint),
        key=lambda i: (raw_weights[i], i),
    )
    if low_candidates:
        trial[low_candidates[0]] += direction
        if rerate(profile, trial).overall == target:
            working[:] = trial
            return target
        for _ in range(12):
            up = [i for i in active_pool if trial[i] != endpoint]
            rev = [j for j in active_pool if trial[j] != origin[j]]
            if not up or not rev:
                break
            low_i = min(up, key=lambda i: (raw_weights[i], abs(trial[i] - origin[i]), i))
            high_j = max(rev, key=lambda j: (raw_weights[j], abs(trial[j] - origin[j]), -j))
            if raw_weights[low_i] >= raw_weights[high_j]:
                break
            before_w = _weighted_sum(profile, trial, pos)
            trial[low_i] += direction
            trial[high_j] -= direction
            if _weighted_sum(profile, trial, pos) == before_w:
                break
            score = rerate(profile, trial).overall
            if score == target:
                working[:] = trial
                return score
            if direction * (score - target) < 0:
                break

    return None


def interpolate(player, values, target, roster):
    """Compute updated attributes for `target` OVR anchored to `player`'s initial stats.

    Upgrades spend 70% on role strengths and 30% on supporting abilities.
    * Always anchors to `player.rating`'s initial attributes so returning `target`
      back to `player.rating.overall` (e.g. 67 -> 70 -> 67) restores the exact
      original attributes untouched.
    """
    profile = player.rating
    origin = tuple(profile.abilities + profile.goalkeeping)
    origin_ovr = profile.overall

    if target == origin_ovr:
        return origin, origin_ovr

    passed = tuple(values)
    if rerate(profile, passed).overall == target and passed == origin:
        return passed, target

    direction = 1 if target > origin_ovr else -1
    endpoint = 99 if direction > 0 else 40
    position = profile.registered_position
    style = bits(player.record, 274, 5)
    style_mods = _STYLE_MODIFIERS.get(style, {})

    raw_weights = position_relevant_weights(position)
    eligible = sorted(raw_weights)
    peer_factors = _peer_growth_factors(
        position, style, origin_ovr, target, direction, eligible, roster
    )

    importance = {
        i: raw_weights[i] * style_mods.get(i, 1.0) * peer_factors.get(i, 1.0)
        for i in eligible
    }

    if direction > 0:
        ranked = sorted(eligible, key=lambda i: (-importance[i], -origin[i], i))
        if position == 0:
            core = list(_GK_PRIMARY_INDICES)
            support = list(_GK_SECONDARY_INDICES)
        else:
            core = ranked[:5]
            support = ranked[5:8]
        for i in core + support:
            importance[i] = (importance[i] * max(1, 99 - origin[i])) ** 0.5
        passes = [core + support]
    elif position == 0:
        primary = [i for i in _GK_PRIMARY_INDICES if i in importance]
        secondary = [i for i in _GK_SECONDARY_INDICES if i in importance]
        passes = [primary, primary + secondary]
    else:
        ranked = sorted(eligible, key=lambda i: (-importance[i], i))
        primary = [
            i for i in ranked
            if (raw_weights[i] >= 0.08 or style_mods.get(i, 1.0) > 1.15)
            and style_mods.get(i, 1.0) >= 0.50
        ][:6]
        if len(primary) < 5:
            primary = ranked[: min(5, len(ranked))]
        secondary = [i for i in ranked if i not in primary]
        passes = [primary, primary + secondary]

    working = list(origin)
    current = origin_ovr

    for active_pool in passes:
        while current != target:
            candidates = sorted(
                (i for i in active_pool if working[i] != endpoint),
                key=lambda i: ((abs(working[i] - origin[i]) + 0.45) / importance[i], i),
            )
            if direction > 0:
                core_gain = sum(working[i] - origin[i] for i in core)
                total_gain = core_gain + sum(working[i] - origin[i] for i in support)
                prefer_core = (7 * (total_gain + 1) + 5) // 10 > core_gain
                preferred = core if prefer_core else support
                candidates.sort(key=lambda i: i not in preferred)
            advanced = False
            for i in candidates:
                working[i] += direction
                score = rerate(profile, working).overall
                if direction * (score - target) <= 0:
                    current = score
                    advanced = True
                    break
                working[i] -= direction
            if not advanced:
                settled = _try_boundary_rebalance(
                    profile,
                    working,
                    origin,
                    active_pool,
                    raw_weights,
                    direction,
                    endpoint,
                    target,
                )
                if settled is not None:
                    current = settled
                break
        if current == target:
            break

    if current == target and direction < 0:
        changed = sorted(
            (i for i in eligible if working[i] != origin[i]),
            key=lambda i: (importance[i], -abs(working[i] - origin[i]), -i),
        )
        for i in changed:
            while working[i] != origin[i]:
                working[i] -= direction
                if rerate(profile, working).overall == target:
                    continue
                working[i] += direction
                break

    return tuple(working), current
