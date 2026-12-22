"""Bedroom shortcuts for the Bedroom dashboard."""

BEDROOM_LAMPS = "light.zigbee_bedroom_lights"
# Someone in the basement, even sitting still (theater and bar mmWave sensors).
BASEMENT_PRESENCE = ["binary_sensor.theater_mmwave_sensor", "binary_sensor.mmwave_sensor_bar"]


def _someone_in_basement():
    """True while either mmWave sees someone. A missing or unavailable sensor counts as no."""
    for sensor in BASEMENT_PRESENCE:
        try:
            if state.get(sensor) == "on":
                return True
        except NameError:  # pyscript raises NameError for an entity that doesn't exist
            pass
    return False


@service
def bedroom_goodnight():
    """Fade the bedroom lamps off, and the basement lights too if nobody is using them.

    The basement is left alone while the theater is in use, Social Mode is on or
    a mmWave sensor sees someone down there.
    """
    light.turn_off(entity_id=BEDROOM_LAMPS, transition=3)

    basement_busy = (
        state.get("binary_sensor.theater_in_use") == "on"
        or state.get("input_select.basement_lighting_mode") == "Social Mode"
        or _someone_in_basement()
    )
    if state.get("binary_sensor.basement_lights_active") == "on" and not basement_busy:
        pyscript.basement_all_off()
