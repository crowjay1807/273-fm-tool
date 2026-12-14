import unittest

from fl27.growth import interpolate, position_relevant_weights
from fl27.players import put
from fl27.studio import Player, rerate
from fl27.vendor.rating import POSITION_COUNT, PlayerAbilities, position_rating


def player(position: int, attribute: int, style: int = 0) -> Player:
    profile = PlayerAbilities(position, (2,) * 13, (attribute,) * 20, (attribute,) * 5, 2)
    rec = bytearray(312)
    put(rec, 274, 5, style)
    return Player(1, bytes(rec), profile, (), "fixture", None)


class GrowthTests(unittest.TestCase):
    def test_large_upgrade_spreads_gains_and_respects_role_and_caps(self):
        for pos in range(POSITION_COUNT):
            with self.subTest(position=pos):
                p = player(pos, 62, style=4)
                origin = p.rating.abilities + p.rating.goalkeeping
                result, score = interpolate(p, origin, 85, [p])
                self.assertEqual(score, 85)
                self.assertEqual(rerate(p.rating, result).overall, score)
                changed = {i for i in range(25) if result[i] != origin[i]}
                self.assertLessEqual(len(changed), 8 if pos else 7)
                self.assertTrue(changed <= position_relevant_weights(pos).keys())
                self.assertTrue(all(a <= b <= 99 for a, b in zip(origin, result)))

    def test_point_budget_and_anchor_role(self):
        p = player(4, 65, style=14)
        v = p.rating.abilities + p.rating.goalkeeping
        out, score = interpolate(p, v, 85, [p])
        self.assertEqual(score, 85)
        gain = [b - a for a, b in zip(v, out)]
        core = (4, 5, 17, 1, 14)
        self.assertLessEqual(abs(sum(gain[i] for i in core) - .7 * sum(gain)), 1)
        support = {i for i in range(20) if i not in core and gain[i] > 0}
        self.assertEqual(support, {13, 16, 18})

    def test_exact_deterministic_and_monotonic(self):
        p = player(4, 73, style=14)
        original = p.rating.abilities + p.rating.goalkeeping
        target = p.rating.overall + 4
        result = interpolate(p, original, target, [p])
        values, score = result
        self.assertEqual(result, interpolate(p, original, target, [p]))
        self.assertEqual(score, target)
        self.assertEqual(rerate(p.rating, values).overall, target)
        self.assertTrue(all(a <= b <= 99 for a, b in zip(original, values)))
        self.assertEqual(values[20:], original[20:])

    def test_zero_weight_irrelevant_stats_never_change_across_all_positions(self):
        for pos in range(POSITION_COUNT):
            p = player(pos, 65 if pos != 0 else 72)
            original = p.rating.abilities + p.rating.goalkeeping
            base_ovr = p.rating.overall
            relevant = position_relevant_weights(pos)

            up_vals, up_score = interpolate(p, original, base_ovr + 3, [p])
            self.assertEqual(up_score, base_ovr + 3)
            for idx in range(25):
                if idx not in relevant:
                    self.assertEqual(
                        up_vals[idx],
                        original[idx],
                        f"Irrelevant stat #{idx} changed for position {pos}",
                    )
            changed_count = sum(1 for a, b in zip(original, up_vals) if a != b)
            self.assertLessEqual(changed_count, 8)

    def test_roundtrip_67_to_70_and_back_to_67_restores_exact_initial_stats(self):
        p = player(12, 63, style=1)
        while p.rating.overall < 67:
            a = p.rating.abilities[0] + 1
            p = player(12, a, style=1)
        initial_ovr = p.rating.overall
        initial_stats = p.rating.abilities + p.rating.goalkeeping

        up_stats, up_ovr = interpolate(p, initial_stats, initial_ovr + 3, [p])
        self.assertEqual(up_ovr, initial_ovr + 3)
        self.assertNotEqual(up_stats, initial_stats)

        restored_stats, restored_ovr = interpolate(p, up_stats, initial_ovr, [p])
        self.assertEqual(restored_ovr, initial_ovr)
        self.assertEqual(restored_stats, initial_stats)

        down_stats, down_ovr = interpolate(p, initial_stats, initial_ovr - 3, [p])
        self.assertEqual(down_ovr, initial_ovr - 3)
        self.assertTrue(all(b <= a for a, b in zip(initial_stats, down_stats)))
        self.assertEqual(interpolate(p, down_stats, initial_ovr, [p]), (initial_stats, initial_ovr))

    def test_playing_style_shapes_attribute_allocation(self):
        poacher = player(12, 68, style=1)
        target_man = player(12, 68, style=4)
        orig = poacher.rating.abilities + poacher.rating.goalkeeping
        goal = poacher.rating.overall + 4

        v_poacher, s1 = interpolate(poacher, orig, goal, [poacher])
        v_target, s2 = interpolate(target_man, orig, goal, [target_man])
        self.assertEqual((s1, s2), (goal, goal))
        aerial_poacher = v_poacher[7] + v_poacher[13] + v_poacher[14]
        aerial_target = v_target[7] + v_target[13] + v_target[14]
        self.assertGreater(aerial_target, aerial_poacher)

    def test_gk_caps_and_unreachable_target(self):
        p = player(0, 98)
        original = p.rating.abilities + p.rating.goalkeeping
        values, score = interpolate(p, original, 120, [p])
        self.assertLess(score, 120)
        self.assertEqual(score, rerate(p.rating, values).overall)
        self.assertEqual(values[:13], original[:13])
        self.assertEqual(values[15:20], original[15:20])
        self.assertTrue(all(v <= 99 for v in values))

    def test_no_op_and_familiarity(self):
        p = player(12, 81)
        values = p.rating.abilities + p.rating.goalkeeping
        self.assertEqual(interpolate(p, values, p.rating.overall, [p]), (values, p.rating.overall))
        no_grades = PlayerAbilities(12, (0,) * 13, values[:20], values[20:], 2)
        self.assertGreater(position_rating(p.rating, 1), position_rating(no_grades, 1))
        self.assertEqual(p.rating.overall, no_grades.overall)


if __name__ == "__main__":
    unittest.main()
