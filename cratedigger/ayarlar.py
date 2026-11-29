"""Doğrulanmış, sır içermeyen v2 ayarları."""
import logging
import math
from datetime import date

DEFAULTS = dict(YABANCI_KANON=90, YABANCI_SENIN=40, YERLI_KANON=50,
                YERLI_SENIN=20, SANATCI_BASINA_EN_FAZLA=5, DEKAD_BASLANGIC=1960,
                BEKLETME_AY=3, BENZER_SAYISI=20, YABANCI_MIN_OY=20, YERLI_MIN_OY=5,
                YABANCI_ESIK=3.90, YERLI_ESIK=3.70, MB_ILISKI=0)


def read(env):
    result = {}
    for key, default in DEFAULTS.items():
        try:
            value = type(default)(env.get(key, default))
            valid = math.isfinite(value) and value >= 0
            if key.endswith('MIN_OY') or key in {'SANATCI_BASINA_EN_FAZLA', 'BENZER_SAYISI'}:
                valid &= value > 0
            if key.endswith('ESIK'):
                valid &= value <= 5
            if key == 'MB_ILISKI':
                valid &= value in (0, 1)
            if key == 'DEKAD_BASLANGIC':
                valid &= 1960 <= value <= date.today().year and value % 10 == 0
            if not valid:
                raise ValueError
        except (ValueError, TypeError, OverflowError):
            logging.getLogger('cratedigger').warning('%s geçersiz; varsayılan %s kullanıldı', key, default)
            value = default
        result[key] = value
    return result
