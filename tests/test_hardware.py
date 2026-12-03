"""Tier 1's pure functions, without the simulator: the wheel maths, the colour reading, the battery
model and the IMU's unwrapping."""
import math

from common import profile
from hardware.base import wheel_speeds
from hardware.battery import charge, drain
from hardware.cargo_sensor import classify
from hardware.imu import unwrap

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


# ---------------------------------------------------------------- battery, imu
BATTERY = profile.load("pioneer_p3dx")["battery"]


def test_standing_still_only_costs_the_idle_drain():
    assert math.isclose(drain(1.0, 0.0, 0.0, 10.0, BATTERY), 1.0 - 10 * BATTERY["idle_drain"])


def test_driving_and_turning_drain_the_battery_faster():
    still = drain(1.0, 0.0, 0.0, 1.0, BATTERY)
    driving = drain(1.0, 0.35, 0.0, 1.0, BATTERY)
    turning = drain(1.0, 0.0, 1.0, 1.0, BATTERY)
    assert driving < still and turning < still
    assert drain(1.0, -0.35, 0.0, 1.0, BATTERY) == driving                  # backwards costs the same


def test_the_battery_level_stays_between_empty_and_full():
    assert drain(0.001, 0.35, 1.0, 100.0, BATTERY) == 0.0
    assert charge(0.99, 100.0, BATTERY) == 1.0
    assert math.isclose(charge(0.5, 2.0, BATTERY), 0.5 + 2 * BATTERY["charge_rate"])


def test_the_imu_heading_is_unwrapped():
    assert math.isclose(unwrap(3.0, -3.0), 2 * math.pi - 3.0)              # past +pi: keeps counting up
    assert math.isclose(unwrap(4 * math.pi + 0.1, 0.2), 4 * math.pi + 0.2)  # two turns left, then a bit
    assert math.isclose(unwrap(0.0, -0.1), -0.1)
