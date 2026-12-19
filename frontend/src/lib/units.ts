// Unit conversions. Each unit is a factor to the category's base unit (temperature is special-cased).
// Indian land units vary by state; the values used are the common ones and are labelled as such.
export type Unit = { id: string; label: string; factor: number };
export type UnitCategory = { id: string; label: string; base: string; units: Unit[] };

const u = (id: string, label: string, factor: number): Unit => ({ id, label, factor });

export const CATEGORIES: UnitCategory[] = [
  {
    id: "length", label: "Length", base: "m", units: [
      u("mm", "Millimetre (mm)", 0.001), u("cm", "Centimetre (cm)", 0.01), u("m", "Metre (m)", 1), u("km", "Kilometre (km)", 1000),
      u("in", "Inch (in)", 0.0254), u("ft", "Foot (ft)", 0.3048), u("yd", "Yard (yd)", 0.9144), u("mi", "Mile (mi)", 1609.344),
      u("nmi", "Nautical mile", 1852), u("um", "Micrometre (µm)", 1e-6),
    ],
  },
  {
    id: "area", label: "Area", base: "m2", units: [
      u("mm2", "Square millimetre (mm²)", 1e-6), u("cm2", "Square centimetre (cm²)", 1e-4), u("m2", "Square metre (m²)", 1),
      u("km2", "Square kilometre (km²)", 1e6), u("in2", "Square inch (in²)", 0.00064516), u("ft2", "Square foot (sq ft)", 0.09290304),
      u("yd2", "Square yard (sq yd / gaj)", 0.83612736), u("acre", "Acre", 4046.8564224), u("ha", "Hectare (ha)", 10000),
      u("are", "Are", 100), u("cent", "Cent (1/100 acre)", 40.468564224), u("guntha", "Guntha (121 sq yd)", 101.17141056),
      u("mi2", "Square mile", 2589988.110336),
    ],
  },
  {
    id: "volume", label: "Volume", base: "m3", units: [
      u("ml", "Millilitre (ml)", 1e-6), u("l", "Litre (l)", 0.001), u("m3", "Cubic metre (m³, CBM)", 1),
      u("cm3", "Cubic centimetre (cm³)", 1e-6), u("in3", "Cubic inch (in³)", 1.6387064e-5), u("ft3", "Cubic foot (ft³, CFT)", 0.028316846592),
      u("yd3", "Cubic yard (yd³)", 0.764554857984), u("galus", "US gallon", 0.003785411784), u("galuk", "UK gallon", 0.00454609),
      u("floz", "US fluid ounce", 2.95735295625e-5), u("cup", "US cup", 2.365882365e-4), u("bbl", "Oil barrel", 0.158987294928),
    ],
  },
  {
    id: "weight", label: "Weight", base: "kg", units: [
      u("mg", "Milligram (mg)", 1e-6), u("g", "Gram (g)", 0.001), u("kg", "Kilogram (kg)", 1), u("t", "Tonne (t)", 1000),
      u("quintal", "Quintal (100 kg)", 100), u("oz", "Ounce (oz)", 0.028349523125), u("lb", "Pound (lb)", 0.45359237),
      u("st", "Stone", 6.35029318), u("tola", "Tola (11.6638 g)", 0.0116638038), u("ct", "Carat (ct)", 0.0002),
      u("ton_us", "US short ton", 907.18474), u("ton_uk", "UK long ton", 1016.0469088),
    ],
  },
  {
    id: "temperature", label: "Temperature", base: "c", units: [
      u("c", "Celsius (°C)", 1), u("f", "Fahrenheit (°F)", 1), u("k", "Kelvin (K)", 1),
    ],
  },
  {
    id: "speed", label: "Speed", base: "mps", units: [
      u("mps", "Metre/second (m/s)", 1), u("kmh", "Kilometre/hour (km/h)", 1 / 3.6), u("mph", "Mile/hour (mph)", 0.44704),
      u("kn", "Knot", 1852 / 3600), u("fps", "Foot/second (ft/s)", 0.3048),
    ],
  },
  {
    id: "data", label: "Data size", base: "B", units: [
      u("bit", "Bit", 0.125), u("B", "Byte (B)", 1), u("KB", "Kilobyte (KB, 1000)", 1e3), u("MB", "Megabyte (MB)", 1e6),
      u("GB", "Gigabyte (GB)", 1e9), u("TB", "Terabyte (TB)", 1e12), u("KiB", "Kibibyte (KiB, 1024)", 1024),
      u("MiB", "Mebibyte (MiB)", 1024 ** 2), u("GiB", "Gibibyte (GiB)", 1024 ** 3), u("TiB", "Tebibyte (TiB)", 1024 ** 4),
    ],
  },
];

export const category = (id: string) => CATEGORIES.find((c) => c.id === id)!;

function toCelsius(v: number, from: string) {
  return from === "f" ? (v - 32) * (5 / 9) : from === "k" ? v - 273.15 : v;
}
function fromCelsius(c: number, to: string) {
  return to === "f" ? c * (9 / 5) + 32 : to === "k" ? c + 273.15 : c;
}

export function convert(value: number, cat: string, from: string, to: string): number {
  if (cat === "temperature") return fromCelsius(toCelsius(value, from), to);
  const c = category(cat);
  const f = c.units.find((x) => x.id === from), t = c.units.find((x) => x.id === to);
  if (!f || !t) throw new Error("unknown unit");
  return (value * f.factor) / t.factor;
}

/** Readable number: up to `sig` significant digits, no exponent for everyday sizes. */
export function fmt(n: number, sig = 8): string {
  if (!Number.isFinite(n)) return "–";
  if (n === 0) return "0";
  const a = Math.abs(n);
  if (a >= 1e15 || a < 1e-9) return n.toExponential(sig - 3);
  return Number(n.toPrecision(sig)).toLocaleString("en-US", { maximumFractionDigits: 10 });
}
