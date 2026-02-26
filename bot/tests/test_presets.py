import pytest

from bot.control.presets import Preset, parse_preset


@pytest.mark.parametrize('value,expected', [('AUTO', Preset.AUTO), ('SCALPING', Preset.SCALPING), ('TEST', Preset.TEST)])
def test_parse_preset_valid_values(value, expected):
    assert parse_preset(value) == expected


@pytest.mark.parametrize('value,expected', [('auto', Preset.AUTO), ('ScAlPiNg', Preset.SCALPING), ('test', Preset.TEST)])
def test_parse_preset_case_insensitive(value, expected):
    assert parse_preset(value) == expected


def test_parse_preset_rejects_unknown():
    with pytest.raises(ValueError):
        parse_preset('INVALID')


def test_invalid_token_rejected():
    with pytest.raises(ValueError):
        parse_preset('INVALID_PRESET')
