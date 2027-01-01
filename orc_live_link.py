"""Canlı P&ID sekmesi ile ana hesap girdileri arasındaki iki yönlü bağ.

Sekmedeki her değişiklik buraya bir olay olarak gelir. Konfigürasyon sekmesinde karşılığı olan
değerler o girdilere yazılır; hepsi ayrıca `live_state` içinde saklanır. Bir girdi sonradan
konfigürasyon sekmesinden değiştirilirse son yazan kazanır ve canlı değer düşer.
"""

import base64
import copy
import functools
import gzip
import math
import urllib.parse
from typing import Any

import fluids_db

EVENT_KEY = "orc_live_event"
STATE_KEY = "live_state"
ACK_KEY = "live_ack"
RECALC_KEY = "live_recalc"
LOAD_KEY = "pending_inputs"
DESIGN_KEY = "design"
DESIGN_FOLLOWS_KEY = "design_follows_inputs"
PARTS_KEY = "plant_parts"

PIPE_DI_MM = {
    "DN80": 82.5,
    "DN100": 102.3,
    "DN125": 127.0,
    "DN150": 154.0,
    "DN200": 204.9,
    "DN250": 254.5,
    "DN300": 303.2,
}
CONDENSER_LABELS = {
    "water": "💧 Su Soğutmalı Kondenser (Su Kulesi / Shell & Tube)",
    "air": "💨 Hava Soğutmalı Kondenser (Air-Cooled Condenser - ACC)",
}
SH_MODES = ["🔗 Otomatik (Kazan Çıkışıyla Aynı)", "✏️ Manuel Giriş (°C)", "📏 Hat Isı Kaybı / ΔT (°C)"]
MANUAL_FLUID = "Manuel Giriş (Özel Akışkan)"
MIXTURE_FLUID = "Özel Egzoz Gazı (Kompozisyon)"
OIL_LABELS = fluids_db.OIL_LABELS | {"Custom Oil": MANUAL_FLUID}

# canlı ad -> (girdi adı, widget anahtarı, alt sınır, üst sınır, çarpan); sınırlar app_web'deki widget sınırlarıdır
_NUMERIC: dict[str, tuple[str, str, float, float, float]] = {
    "T_air_in": ("t_air_in", "cfg_t_air_in", 5.0, 55.0, 1.0),
    "T_cw_in": ("t_cw_in", "cfg_t_cw_in", 5.0, 40.0, 1.0),
    "acc_fan_eff": ("acc_fan_eff", "cfg_acc_fan_eff", 30.0, 90.0, 100.0),
    "cw_pump_eff": ("cw_pump_eff", "cfg_cw_pump_eff", 30.0, 90.0, 100.0),
    "pump_eff": ("pump_efficiency", "cfg_pump_efficiency", 0.05, 1.0, 1.0),
    "delta_T_pipe_loss": ("sh_pipe_loss_c", "cfg_sh_pipe_loss_c", 0.0, 50.0, 1.0),
    "T_oil_sh_in": ("sh_t_oil_in_manual", "cfg_sh_t_oil_in_manual", 120.0, 350.0, 1.0),
    "st_kettle_dome_ratio": ("st_kettle_dome_ratio", "cfg_st_kettle_dome_ratio", 1.2, 3.0, 1.0),
    "st_baffle_cut": ("st_baffle_cut_pct", "cfg_st_baffle_cut", 15.0, 45.0, 1.0),
    "st_baffle_pitch": ("st_baffle_spacing_mm", "cfg_st_baffle_pitch", 50.0, 1000.0, 1.0),
    "st_pinch_min_target": ("st_pinch_min_target_c", "cfg_st_pinch_min_target", 2.0, 30.0, 1.0),
    "ph_shell_fouling": ("st_shell_fouling", "cfg_st_shell_fouling", 0.0, 0.005, 1.0),
    "ph_tube_fouling": ("st_tube_fouling", "cfg_st_tube_fouling", 0.0, 0.005, 1.0),
    "glide_c": ("glide_c", "cfg_glide_c", 0.0, 50.0, 1.0),
    "t_subcool": ("t_subcool", "cfg_t_subcool", -200.0, 500.0, 1.0),
    "whru_T_hot_out_opt": ("T_hot_out_opt", "cfg_T_hot_out_opt", -200.0, 1500.0, 1.0),
    "whru_T_cold_out_opt": ("T_cold_out_opt", "cfg_T_cold_out_opt", -200.0, 1500.0, 1.0),
}
_CHOICES = {
    "whru_exch_type": "exch_type",
    "whru_flow_type": "flow_type",
    "whru_calc_purpose": "calc_purpose",
    "whru_u_mode": "u_calc_mode",
    "whru_solver_method": "solver_method",
    "st_tema_type": "st_tema_type",
    "st_demister_type": "st_demister_type",
}

_MIX_SRC = ("hot_fluid_sel", "hot_mix_data", "hot_mix_basis")
_OIL_SRC = ("hot_fluid_sel", "cold_fluid_sel", "hot_props_typed", "cold_props_typed")
# Kayıtlı girdi adı -> widget anahtarı; listede olmayanlarda "cfg_" + ad
_WIDGET_KEYS = {target[0]: target[1] for target in _NUMERIC.values()} | {
    "st_shell_p_des_bar": "cfg_st_shell_p_des",
    "st_tube_p_des_bar": "cfg_st_tube_p_des",
}
# Kayıtlar kg/s ve °C tutar; değer yüklenince birim seçimi de bunlara döner
_UNIT_KEYS = {
    "m_hot": ("u_m_hot", "kg/s"),
    "m_cold": ("u_m_cold", "kg/s"),
    "T_hot_in": ("u_t_hot", "°C"),
    "T_cold_in": ("u_t_cold", "°C"),
    "T_hot_out_opt": ("u_t_hot_out", "°C"),
    "T_cold_out_opt": ("u_t_cold_out", "°C"),
}
_SH_SRC = ("sh_t_oil_in_mode", "sh_t_oil_in_manual", "sh_pipe_loss_c")
# canlı ad -> değişirse canlı değeri geçersiz kılan konfigürasyon girdileri (current_data adları)
_SOURCES: dict[str, tuple[str, ...]] = {
    **{live: (target[0],) for live, target in _NUMERIC.items()},
    **{live: (name,) for live, name in _CHOICES.items()},
    "delta_T_pipe_loss": _SH_SRC,
    "T_oil_sh_in": _SH_SRC,
    "is_manual_t_sh_in": _SH_SRC,
    "enable_multizone": ("enable_multizone",),
    "condenser_type": ("condenser_type",),
    "boilers": ("m_flue", "T_flue_in"),
    "m_oil": ("m_oil",),
    "m_cp": ("m_cp",),
    "P_evap_bar": ("P_evap_bar",),
    "P_cond_bar": ("P_cond_bar",),
    "sh_shell_fouling": ("st_shell_fouling",),
    "sh_tube_fouling": ("st_tube_fouling",),
    "pipes.supply": ("pipe_di_mm", "pipe_length_m"),
    **dict.fromkeys(
        ("flue_gas_mix", "flue_gas_basis", "flue_gas_preset", "flue_gas_is_manual", "flue_cp_auto")
        + ("flue_gas_cp", "flue_gas_rho", "flue_gas_mu"),
        _MIX_SRC,
    ),
    **dict.fromkeys(("oil_fluid_sel", "oil_manual", "oil_rho", "oil_cp", "oil_mu", "oil_k"), _OIL_SRC),
}
# Eşanjör hesabıyla birlikte saklanan girdiler: UA ancak hesaplandığı debi ve akışkanla anlamlıdır
_PART_INPUTS = {
    "boiler": ("m_flue", "T_flue_in", "flue_gas_cp", "flue_gas_rho", "flue_gas_mu", "flue_gas_k", "flue_typed"),
    "orc": ("m_cp", "T_cp_in", "orc_fluid_sel"),
}
# Raporun ve şemanın aynı adla okuduğu, konfigürasyon sekmesinde karşılığı olmayan tesis değerleri
_PLANT_KEYS = (
    "n_boilers",
    "bypass_ratio",
    "P_evap_bar",
    "P_cond_bar",
    "m_cp",
    "orc_fluid_sel",
    "UA_sh",
    "UA_ph",
    "enable_recuperator",
    "recup_eff",
    "subcooling_k",
)


def is_oil(label: Any) -> bool:
    text = str(label or "")
    return "therm" in text.lower() or any(k in text for k in ("Calflo", "Kunlun", "Maxtop", "Yağ", "Oil"))


def is_orc_fluid(label: Any) -> bool:
    return any(k in str(label) for k in ("Cyclopentane", "Pentane", "Butane", "R245fa", "R134a", "Toluene"))


def is_flue(label: Any) -> bool:
    return any(k in str(label or "") for k in ("Egzoz", "Flue", "Gaz", "Gas", "Air"))


def oil_side(hot_sel: Any, cold_sel: Any) -> str | None:
    if is_oil(cold_sel) or (is_flue(hot_sel) and cold_sel == MANUAL_FLUID):
        return "cold"
    return "hot" if is_oil(hot_sel) else None


def _current(ss: Any, name: str, defaults: dict[str, Any]) -> Any:
    for key in (f"cfg_{name}", name):
        if ss.get(key) is not None:
            return ss[key]
    return defaults.get(name)


def _set(ss: Any, name: str, value: Any, widget: str | None = None) -> None:
    ss[name] = value
    ss[widget or f"cfg_{name}"] = value


def load_inputs(ss: Any, choices: dict[str, list[str]]) -> None:
    """Şablon veya kayıt dosyasından bekleyen değerleri girdilere yaz (widget'lardan önce çağrılır).

    Anahtarlı bir widget, varsayılan değeri değişse de tarayıcıdaki değerini korur; bu yüzden
    değer doğrudan widget anahtarına yazılır.
    """
    limits = {target[0]: target[2:4] for target in _NUMERIC.values()}
    for name, value in ss.pop(LOAD_KEY, {}).items():
        ss[name] = value
        if name in _UNIT_KEYS:
            unit_key, unit = _UNIT_KEYS[name]
            ss[unit_key] = unit
        if name == "condenser_type":
            value = CONDENSER_LABELS.get(value)
        widget = _WIDGET_KEYS.get(name, f"cfg_{name}")
        if name in choices and value not in choices[name]:
            ss[name] = value = choices[name][0]
        if value is None or value == -999.0:
            ss.pop(widget, None)
            continue
        if type(value) is int:
            value = float(value)
        if name in limits and isinstance(value, float):
            value = min(limits[name][1], max(limits[name][0], value))
        ss[widget] = value


def _finite(value: Any) -> bool:
    """Tarayıcıdan gelen değerdeki tüm sayılar sonlu ve negatif değil mi (iç içe yapılar dahil)."""
    if isinstance(value, dict):
        return all(_finite(v) for v in value.values())
    if isinstance(value, list):
        return all(_finite(v) for v in value)
    return not isinstance(value, (int, float)) or (math.isfinite(value) and value >= 0)


def apply_event(ss: Any, defaults: dict[str, Any], choices: dict[str, list[str]], allowed_flows: Any) -> bool:
    """Yeni bir canlı değişiklik varsa girdilere yaz. Widget'lar oluşturulmadan önce çağrılmalıdır."""
    event = ss.get(EVENT_KEY)
    if not event or event["id"] == ss.get(ACK_KEY):
        return False
    ss[ACK_KEY] = event["id"]
    if event.get("reset_design"):
        ss.pop(DESIGN_KEY, None)
        ss[DESIGN_FOLLOWS_KEY] = True
    edits = {k: v for k, v in event["edits"].items() if v is not None and _finite(v)}
    if edits.get("m_oil") == 0:
        del edits["m_oil"]
    if not edits:
        return False
    live = {k: e["v"] for k, e in (ss.get(STATE_KEY) or {}).items()}
    live.update(edits)

    for key in _NUMERIC.keys() & edits.keys():
        name, widget, low, high, factor = _NUMERIC[key]
        value = min(high, max(low, float(edits[key]) * factor))
        _set(ss, name, value, widget)
        live[key] = edits[key] = value / factor
        if name in _UNIT_KEYS:
            ss[_UNIT_KEYS[name][0]] = _UNIT_KEYS[name][1]

    for key, name in _CHOICES.items():
        if edits.get(key) in choices.get(name, ()):
            _set(ss, name, edits[key])
    if edits.keys() & {"whru_exch_type", "whru_flow_type"}:
        flows = allowed_flows(_current(ss, "exch_type", defaults))
        if _current(ss, "flow_type", defaults) not in flows:
            _set(ss, "flow_type", flows[0])
            live["whru_flow_type"] = edits["whru_flow_type"] = flows[0]

    if "enable_multizone" in edits:
        _set(ss, "enable_multizone", bool(edits["enable_multizone"]))
    if edits.get("condenser_type") in CONDENSER_LABELS:
        ss["condenser_type"] = edits["condenser_type"]
        ss["cfg_condenser_type"] = CONDENSER_LABELS[edits["condenser_type"]]

    if edits.keys() & {"is_manual_t_sh_in", "T_oil_sh_in", "delta_T_pipe_loss"}:
        manual = live.get("is_manual_t_sh_in", "Manuel" in str(_current(ss, "sh_t_oil_in_mode", defaults)))
        loss = live.get("delta_T_pipe_loss", 0.0)
        _set(ss, "sh_t_oil_in_mode", SH_MODES[1] if manual else SH_MODES[2] if loss > 0 else SH_MODES[0])

    if "pipes.supply" in edits:
        pipe = edits["pipes.supply"]
        di = min(350.0, max(40.0, float(pipe["di_mm"])))
        length = min(500.0, max(5.0, float(pipe["length_m"])))
        standard = abs(PIPE_DI_MM.get(pipe["dn"], -1.0) - di) < 0.05
        _set(ss, "pipe_dn_sel", f"{pipe['dn']} (Di={di:.1f} mm)" if standard else "Özel / Manuel")
        _set(ss, "pipe_di_mm", di)
        _set(ss, "pipe_length_m", length)
        live["pipes.supply"] = edits["pipes.supply"] = {**pipe, "di_mm": di, "length_m": length}

    _apply_flue_gas(ss, defaults, edits, live)
    _apply_oil(ss, defaults, edits, live)

    # Aynı olaydaki değerlerin kaynakları widget'lar çizildikten sonra resolve() içinde kaydedilir
    old = ss.get(STATE_KEY) or {}
    # Evaporatör kirliliği kızdırıcınınkiyle aynı girdiye yazılır; bu yazım kızdırıcıdaki değeri düşürmesin
    fresh = edits.keys() | {f"sh{k[2:]}" for k in edits if k.startswith("ph_")}
    ss[STATE_KEY] = {k: {"v": v, "src": None if k in fresh else old[k]["src"]} for k, v in live.items()}
    ss[RECALC_KEY] = True
    return True


def _apply_flue_gas(ss: Any, defaults: dict[str, Any], edits: dict[str, Any], live: dict[str, Any]) -> None:
    if not live.get("flue_gas_is_manual"):
        for key in ("flue_gas_cp", "flue_gas_rho", "flue_gas_mu"):
            live.pop(key, None)
    if live.get("flue_cp_auto"):  # yalnız yoğunluk veya viskozite elle girildi; cp gaz sıcaklığını izler
        live.pop("flue_gas_cp", None)
    if not is_flue(_current(ss, "hot_fluid_sel", defaults)):
        return
    if edits.keys() & {"boilers", "n_boilers"} and "boilers" in live:
        active = live["boilers"][: int(live.get("n_boilers", 2))]
        m_total = sum(b["m_flue"] for b in active)
        if m_total > 0:
            _set(ss, "m_hot", max(0.001, m_total))
            _set(ss, "T_hot_in", sum(b["m_flue"] * b["T_flue_in"] for b in active) / m_total)
            ss["u_m_hot"], ss["u_t_hot"] = "kg/s", "°C"
            edits["boilers"] = live["boilers"]  # kaynakları yeni toplam debiyle yeniden kaydet
    if edits.keys() & {"flue_gas_mix", "flue_gas_basis"}:
        mix = {k: float(v) for k, v in live.get("flue_gas_mix", {}).items() if v > 0}
        if mix:
            ss["hot_mix_data"] = mix
        ss["hot_mix_basis"] = live.get("flue_gas_basis") or ss.get("hot_mix_basis") or "mole"
        label = str(_current(ss, "hot_fluid_sel", defaults))
        if "Egzoz" not in label and "Kompozisyon" not in label:
            _set(ss, "hot_fluid_sel", MIXTURE_FLUID)


def _apply_oil(ss: Any, defaults: dict[str, Any], edits: dict[str, Any], live: dict[str, Any]) -> None:
    for key in ("oil_rho", "oil_cp", "oil_mu", "oil_k"):
        if key not in live.get("oil_manual", ()):
            live.pop(key, None)
    side = oil_side(_current(ss, "hot_fluid_sel", defaults), _current(ss, "cold_fluid_sel", defaults))
    if side is None:
        return
    if edits.get("oil_fluid_sel") in OIL_LABELS:
        _set(ss, f"{side}_fluid_sel", OIL_LABELS[edits["oil_fluid_sel"]])
    if edits.get("m_oil"):
        _set(ss, f"m_{side}", max(0.001, float(edits["m_oil"])))
        ss[f"u_m_{side}"] = "kg/s"


def resolve(ss: Any, current_data: dict[str, Any]) -> dict[str, Any]:
    """Konfigürasyon sekmesinden değiştirilmiş canlı değerleri düşür, kalanları current_data'ya işle."""
    state = ss.get(STATE_KEY) or {}
    kept = {}
    # Listedeki yağın özellikleri yalnızca tablosundan gelir; eski kayıtlardaki elle girilmiş değerler bırakılır
    listed_oil = current_data.get("oil_fluid_sel") in fluids_db.OIL_LABELS.values()
    for key, entry in state.items():
        if listed_oil and key in ("oil_manual", "oil_rho", "oil_cp", "oil_mu", "oil_k"):
            continue
        src = [current_data.get(name) for name in _SOURCES.get(key, ())]
        if entry["src"] is None or entry["src"] == src:
            kept[key] = {"v": entry["v"], "src": src}
    ss[STATE_KEY] = kept
    live = {k: e["v"] for k, e in kept.items()}
    current_data[STATE_KEY] = kept
    current_data.update({k: live[k] for k in _PLANT_KEYS if k in live})
    for i, boiler in enumerate(live.get("boilers", ()), start=1):
        current_data[f"m_flue_{i}"] = boiler["m_flue"]
        current_data[f"t_flue_in_{i}"] = boiler["T_flue_in"]
        current_data[f"split_{i}"] = boiler["split"]
    return live


def unlinked(live: dict[str, Any], hot_sel: Any, cold_sel: Any) -> list[str]:
    """Konfigürasyon sekmesindeki akışkanlar uymadığı için ana hesaba yazılamayan canlı değer grupları."""
    out = []
    if live.keys() & {"boilers", "flue_gas_mix", "flue_gas_cp"} and not is_flue(hot_sel):
        out.append("baca gazı")
    if live.keys() & {"m_oil", "oil_fluid_sel", "oil_manual"} and oil_side(hot_sel, cold_sel) is None:
        out.append("kızgın yağ")
    return out


def forget(ss: Any) -> None:
    """Bütün canlı değerleri, tasarım noktasını ve saklanan eşanjör hesaplarını bırak."""
    ss[STATE_KEY] = {}
    for key in (DESIGN_KEY, DESIGN_FOLLOWS_KEY, PARTS_KEY):
        ss.pop(key, None)


def exchanger(hot_sel: Any, cold_sel: Any) -> str | None:
    """Ana hesabın tesisteki yeri: "boiler" (baca gazı ile yağ), "orc" (yağ ile siklopentan) ya da hiçbiri."""
    if is_flue(hot_sel) and oil_side(hot_sel, cold_sel) == "cold":
        return "boiler"
    if oil_side(hot_sel, cold_sel) == "hot" and (is_orc_fluid(cold_sel) or cold_sel == MANUAL_FLUID):
        return "orc"
    return None


def new_design(ss: Any, current_data: dict[str, Any], ua: float) -> bool:
    """HESAPLA'dan sonra UA'yı [kW/K] yalnız hesaplanan eşanjöre yaz; diğer eşanjörün son hesabı saklı kalır.

    Döndürülen değer, canlı sekmede elle değiştirilmiş bir UA değerinin yeni tasarımla ezilip ezilmediğidir.
    """
    old_design = ss.pop(DESIGN_KEY, None)
    ss.pop(DESIGN_FOLLOWS_KEY, None)
    name = exchanger(current_data["hot_fluid_sel"], current_data["cold_fluid_sel"])
    if name is None:
        return False
    if name == "boiler":
        new = {"UA_boilers": ua}
    elif "Evaporatör" in str(current_data["calc_purpose"]):
        new = {"UA_ph": ua}
    else:
        new = {"UA_ph": ua * 0.70, "UA_sh": ua * 0.30}
    parts = ss.get(PARTS_KEY) or {}
    old_part_ua = parts.get(name, {}).get("ua", {})
    inputs = {k: current_data[k] for k in _PART_INPUTS[name] if current_data.get(k) is not None}
    ss[PARTS_KEY] = {**parts, name: {"ua": {**old_part_ua, **new}, "inputs": inputs}}
    # Canlı sekmede elle girilen değer, aynı eşanjörün yeni hesabına yerini bırakır
    old_live = ss.get(STATE_KEY) or {}
    replaced = any(k in old_live for k in new)
    live = {k: e for k, e in old_live.items() if k not in new}
    if name == "boiler" and "boilers" in live:
        entry = live["boilers"]
        old_tot = old_part_ua.get("UA_boilers")
        old_n = max(1, int((old_design or current_data).get("n_boilers") or 1))
        old_each = (float(old_tot) / old_n) if old_tot else 35.0
        n_active = max(1, int(current_data.get("n_boilers") or old_n))
        # liveSnapshot() her kazan düzenlemesinde UA'yı da taşır; yalnız gerçek farklılaşma "elle girildi" sayılır
        if any("UA" in b and abs(float(b["UA"]) - old_each) > 0.05 for b in entry["v"][:n_active]):
            replaced = True
        live["boilers"] = {**entry, "v": [{k: v for k, v in b.items() if k != "UA"} for b in entry["v"]]}
    ss[STATE_KEY] = live
    return replaced


def add_parts(ss: Any, current_data: dict[str, Any]) -> None:
    """Kazan ve siklopentan hesaplarının saklanan UA'larını, o an seçili olmayanın girdileriyle birlikte ekle."""
    parts = ss.get(PARTS_KEY) or {}
    here = exchanger(current_data["hot_fluid_sel"], current_data["cold_fluid_sel"])
    for name, part in parts.items():
        current_data.update(part["ua"])
        if name != here:
            current_data.update(part["inputs"])
    current_data[PARTS_KEY] = parts


def fix_design(ss: Any, current_data: dict[str, Any]) -> None:
    """Canlı tesisin tasarım noktasını current_data'ya ekle.

    Eşanjör UA'ları, türbin ve kondenser bu noktaya göre boyutlanır; sonraki değişiklikler aynı donanımın yeni
    çalışma noktasıdır. Nokta her HESAPLA'da, şablonda ve dosya yüklemede yenilenir; ilk hesaptan önce girdileri izler.
    """
    untouched = not (ss.get("calc_cache") or ss.get(STATE_KEY))
    if DESIGN_KEY not in ss or (untouched and ss.get(DESIGN_FOLLOWS_KEY)):  # dosyadan gelen nokta izlemez, korunur
        ss[DESIGN_KEY] = copy.deepcopy(current_data)
        ss[DESIGN_FOLLOWS_KEY] = untouched
    current_data[DESIGN_KEY] = ss[DESIGN_KEY]


# Sayfa sıkıştırılmış gelir ve kendini açar: adres her yeniden çalıştırmada tarayıcıya gider
_LOADER = """<meta charset="utf-8"><script>
new Response(new Blob([Uint8Array.from(atob("__PAGE__"), c => c.charCodeAt(0))]).stream()
  .pipeThrough(new DecompressionStream("gzip"))).text().then(t => { document.open(); document.write(t); document.close(); });
</script><!--"""


@functools.lru_cache(maxsize=1)
def _component() -> Any:
    """Canlı sayfayı data: adresiyle ver; portalın giriş kapısı sitenin kendi sayfalarını çerçevede engelliyor."""
    import streamlit.components.v1 as components

    from orc_schematic_component import get_orc_schematic_html

    packed = base64.b64encode(gzip.compress(get_orc_schematic_html(live_link=True).encode())).decode()
    page = urllib.parse.quote(_LOADER.replace("__PAGE__", packed))  # sondaki "<!--" Streamlit'in eklediği sorguyu yutar
    return components.declare_component("orc_live", url="data:text/html;charset=utf-8," + page)


def render_live(ss: Any, current_data: dict[str, Any]) -> None:
    component = _component()
    component(data=current_data, ack=ss.get(ACK_KEY), key=EVENT_KEY, default=None)
