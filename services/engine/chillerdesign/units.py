"""Unit conversions. The engine works in SI; these are for display and import."""

KW_PER_TR = 3.516852842  # 1 ton of refrigeration = 12,000 Btu/h
PA_PER_PSI = 6894.757293
M_PER_FT = 0.3048
M3S_PER_GPM = 6.30901964e-5  # US gallon per minute
PA_PER_FT_WATER = 2989.067  # ft of water column at 4 degC
KW_PER_HP = 0.745699872
G = 9.80665  # standard gravity, m/s2


def kw_to_tr(kw: float) -> float:
    return kw / KW_PER_TR


def tr_to_kw(tr: float) -> float:
    return tr * KW_PER_TR


def c_to_f(c: float) -> float:
    return c * 9.0 / 5.0 + 32.0


def f_to_c(f: float) -> float:
    return (f - 32.0) * 5.0 / 9.0


def dk_to_df(dk: float) -> float:
    """Temperature difference K -> degF."""
    return dk * 9.0 / 5.0


def m3s_to_ls(q: float) -> float:
    return q * 1000.0


def m3s_to_gpm(q: float) -> float:
    return q / M3S_PER_GPM


def m3s_to_m3h(q: float) -> float:
    return q * 3600.0
