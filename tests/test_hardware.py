"""Tier 1's two pure functions, without the simulator: the wheel maths and the colour reading."""
from common import profile
from hardware.base import wheel_speeds
from hardware.cargo_sensor import classify

P3DX = profile.load("pioneer_p3dx")["base"]


def test_straight_ahead_turns_both_wheels_equally():
    left, right = wheel_speeds(0.3, 0.0, P3DX)
    assert left == right == 0.3 / P3DX["wheel_radius"]


def test_turning_left_runs_the_right_wheel_faster():
    left, right = wheel_speeds(0.0, 1.0, P3DX)
    assert right > 0 > left and right == -left


def test_wheels_are_clipped_to_the_profiles_limit_whoever_commands():
    left, right = wheel_speeds(5.0, 0.0, P3DX)                  # 5 m/s: far too fast
    assert left == right == P3DX["max_wheel_speed"]


def test_cargo_sensor_names_a_measured_colour_by_its_strongest_channel():
    assert classify((0.95, 0.05, 0.10)) == "red"
    assert classify((0.05, 0.85, 0.25)) == "green"
    assert classify((0.10, 0.30, 1.00)) == "blue"
