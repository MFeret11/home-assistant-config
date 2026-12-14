# /config/pyscript/xmas_lights.py
#
# Front porch Christmas lights: on at sunset, off at OFF_TIME. Sunset turns them on
# only during the holiday season (SEASON_START to SEASON_END, which wraps past
# New Year). Outside it they stay off, so the plug can stay
# plugged in all year. Turning the lights on or off by hand still works;
# the next scheduled time simply does its normal thing.

PLUG = "switch.front_porch_xmas_light_plug"
OFF_TIME = "23:59"
SEASON_START = (11, 20)  # (month, day): Nov 20
SEASON_END = (1, 6)      # (month, day): Jan 6, inclusive


def in_season():
    """True between SEASON_START and SEASON_END (the range wraps past New Year)."""
    import datetime
    today = datetime.date.today()
    md = (today.month, today.day)
    return md >= SEASON_START or md <= SEASON_END


@time_trigger("once(sunset)")
def xmas_lights_on():
    if in_season():
        switch.turn_on(entity_id=PLUG)


@time_trigger(f"once({OFF_TIME})")
def xmas_lights_off():
    # Every night, season or not, so lights left on never run all night.
    switch.turn_off(entity_id=PLUG)
