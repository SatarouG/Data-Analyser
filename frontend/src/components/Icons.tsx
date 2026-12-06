import React from "react";

type P = React.SVGProps<SVGSVGElement>;
const S = (d: React.ReactNode, fill = false) => (p: P) => (
  <svg viewBox="0 0 24 24" fill={fill ? "currentColor" : "none"} stroke={fill ? "none" : "currentColor"} strokeWidth={1.9}
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...p}>{d}</svg>
);

export const I = {
  home: S(<path d="M3 11.2 12 3.5l9 7.7V21a.8.8 0 0 1-.8.8h-5.4v-6.6H9.2v6.6H3.8A.8.8 0 0 1 3 21z" />, true),
  bolt: S(<path d="M13.5 2 4.5 13.5h6.2L9.5 22l9-11.6h-6.3z" />, true),
  bars: S(<><rect x="3" y="12" width="4.2" height="9" rx=".8" /><rect x="9.9" y="7" width="4.2" height="14" rx=".8" /><rect x="16.8" y="3" width="4.2" height="18" rx=".8" /></>, true),
  pie: S(<><path d="M11 3.1A9 9 0 1 0 20.9 13H11z" /><path d="M13 2v9h9A9 9 0 0 0 13 2z" /></>, true),
  bell: S(<path d="M12 2.5a1.5 1.5 0 0 1 1.5 1.5v.6A6.5 6.5 0 0 1 18.5 11v4.2l1.9 2.6a.8.8 0 0 1-.6 1.2H4.2a.8.8 0 0 1-.6-1.2l1.9-2.6V11a6.5 6.5 0 0 1 5-6.4V4A1.5 1.5 0 0 1 12 2.5zM9.5 20.2h5a2.5 2.5 0 0 1-5 0z" />, true),
  report: S(<path d="M6 2h8.5L20 7.5V21a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zm8 1.5V8h4.5zM8 11v1.6h8V11zm0 3.4V16h8v-1.6zm0 3.4v1.6h5.5v-1.6z" />, true),
  trend: S(<><path d="M2.5 17.5 9 11l4 4 8.5-8.5" strokeWidth={2.6} /><path d="M15.5 6.5h6v6" strokeWidth={2.6} /></>),
  gear: S(<path d="M10.3 2h3.4l.5 2.6a8 8 0 0 1 2 1.2l2.5-.9 1.7 3-2 1.7a8 8 0 0 1 0 2.4l2 1.7-1.7 3-2.5-.9a8 8 0 0 1-2 1.2l-.5 2.6h-3.4l-.5-2.6a8 8 0 0 1-2-1.2l-2.5.9-1.7-3 2-1.7a8 8 0 0 1 0-2.4l-2-1.7 1.7-3 2.5.9a8 8 0 0 1 2-1.2zM12 8.6a3.4 3.4 0 1 0 0 6.8 3.4 3.4 0 0 0 0-6.8z" />, true),
  calendar: S(<><rect x="3.5" y="5" width="17" height="15.5" rx="2" /><path d="M3.5 9.5h17M8 3v4M16 3v4M7.5 13h2M11 13h2M14.5 13h2M7.5 16.5h2M11 16.5h2" /></>),
  chevron: S(<path d="m6 9 6 6 6-6" strokeWidth={2.2} />),
  right: S(<path d="M5 12h14M13 6l6 6-6 6" strokeWidth={2.2} />),
  upload: S(<><path d="M12 16V4M7 9l5-5 5 5" /><path d="M4 15v4a1.5 1.5 0 0 0 1.5 1.5h13A1.5 1.5 0 0 0 20 19v-4" /></>),
  download: S(<><path d="M12 4v12M7 11l5 5 5-5" /><path d="M4 15v4a1.5 1.5 0 0 0 1.5 1.5h13A1.5 1.5 0 0 0 20 19v-4" /></>),
  gauge: S(<><path d="M3.5 16a8.5 8.5 0 1 1 17 0" strokeWidth={3} /><path d="m12 16 4.2-5.2" strokeWidth={2.6} /><circle cx="12" cy="16" r="1.6" fill="currentColor" /></>),
  thermo: S(<><path d="M10 13.6V5a2 2 0 1 1 4 0v8.6a4 4 0 1 1-4 0z" strokeWidth={2} /><circle cx="12" cy="17" r="2" fill="currentColor" /><path d="M12 15V8.5" strokeWidth={2.2} /></>),
  droplet: S(<path d="M12 2.5s6.5 7.2 6.5 12a6.5 6.5 0 0 1-13 0c0-4.8 6.5-12 6.5-12z" />, true),
  shield: S(<><path d="M12 2.5 4.5 5.5v6c0 5 3.3 8.7 7.5 10 4.2-1.3 7.5-5 7.5-10v-6z" strokeWidth={2.2} /><path d="m8.6 12 2.4 2.4 4.6-4.8" strokeWidth={2.4} /></>),
  dollar: S(<><circle cx="12" cy="12" r="9.2" strokeWidth={2} /><path d="M15 8.6c-.6-.9-1.7-1.4-3-1.4-1.7 0-3 .9-3 2.3 0 3.1 6.2 1.7 6.2 5 0 1.4-1.4 2.4-3.2 2.4-1.4 0-2.6-.6-3.2-1.6M12 5.5v13" strokeWidth={1.8} /></>),
  users: S(<><circle cx="9" cy="8" r="3.4" /><path d="M2.8 20c.5-3.4 3-5.5 6.2-5.5s5.7 2.1 6.2 5.5" /><circle cx="17" cy="9" r="2.6" /><path d="M16.8 14.2c2.5.2 4.2 2 4.5 4.8" /></>),
  rows: S(<><rect x="3.5" y="4" width="17" height="16" rx="2" /><path d="M3.5 9.3h17M3.5 14.6h17M9 4v16" /></>),
  cart: S(<><path d="M2.5 3.5h2.6l2.3 11h10.4l2.2-7.7H6.3" /><circle cx="9" cy="19" r="1.5" /><circle cx="17" cy="19" r="1.5" /></>),
  box: S(<><path d="m12 2.8 8.5 4.6v9.2L12 21.2l-8.5-4.6V7.4z" /><path d="M3.8 7.6 12 12l8.2-4.4M12 12v9" /></>),
  clock: S(<><circle cx="12" cy="12" r="9" strokeWidth={2} /><path d="M12 7v5.2l3.4 2" strokeWidth={2.2} /></>),
  activity: S(<path d="M2.5 12.5h4l2.5-7 5 14 2.6-7h4.9" strokeWidth={2.4} />),
  chart: S(<><path d="M3.5 3.5v17h17" /><path d="m7 15 4-4.5 3 2.5 5.5-6.5" strokeWidth={2.2} /></>),
  layers: S(<><path d="m12 3 9 4.6-9 4.6-9-4.6z" /><path d="m3 12.2 9 4.6 9-4.6M3 16.6l9 4.6 9-4.6" /></>),
  star: S(<path d="m12 2.8 2.8 5.9 6.4.8-4.7 4.5 1.2 6.4L12 17.3l-5.7 3.1 1.2-6.4-4.7-4.5 6.4-.8z" />, true),
  sparkle: (p: P) => (
    <svg viewBox="0 0 32 32" aria-hidden="true" {...p}>
      <defs><linearGradient id="spk" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#ffffff" /><stop offset="1" stopColor="#7ab8ff" /></linearGradient></defs>
      <path d="M13 3.5c.8 5.3 3.7 8.2 9 9-5.3.8-8.2 3.7-9 9-.8-5.3-3.7-8.2-9-9 5.3-.8 8.2-3.7 9-9z" fill="url(#spk)" />
      <path d="M24.5 17.5c.4 2.7 1.8 4.1 4.5 4.5-2.7.4-4.1 1.8-4.5 4.5-.4-2.7-1.8-4.1-4.5-4.5 2.7-.4 4.1-1.8 4.5-4.5z" fill="#9fd0ff" />
      <path d="M24 3c.3 1.7 1.1 2.5 2.8 2.8-1.7.3-2.5 1.1-2.8 2.8-.3-1.7-1.1-2.5-2.8-2.8C22.9 5.5 23.7 4.7 24 3z" fill="#cfe6ff" />
    </svg>
  ),
  send: S(<path d="M21.5 2.5 10.6 13.4M21.5 2.5 14.6 21.5l-4-8.1-8.1-4z" strokeWidth={2.2} />),
  user: S(<><circle cx="12" cy="7.6" r="4.4" /><path d="M3.5 21.5c.6-4.6 4-7.3 8.5-7.3s7.9 2.7 8.5 7.3z" /></>, true),
  check: S(<><circle cx="12" cy="12" r="10" fill="currentColor" stroke="none" /><path d="m7.5 12.3 3 3 6-6.2" stroke="#0a1326" strokeWidth={2.6} /></>),
  info: S(<><circle cx="12" cy="12" r="9" /><path d="M12 11v6M12 7.5v.2" strokeWidth={2.4} /></>),
  warn: S(<><path d="M12 3.5 22 20.5H2z" /><path d="M12 10v4.5M12 17.5v.2" strokeWidth={2.4} /></>),
  x: S(<path d="M6 6l12 12M18 6 6 18" strokeWidth={2.2} />),
  eye: S(<><path d="M1.5 12S5.5 5 12 5s10.5 7 10.5 7-4 7-10.5 7S1.5 12 1.5 12z" /><circle cx="12" cy="12" r="3" /></>),
  eyeOff: S(<><path d="M3 3l18 18M10.6 5.1A10.6 10.6 0 0 1 12 5c6.5 0 10.5 7 10.5 7a17 17 0 0 1-3.1 3.9M6.5 6.6C3.4 8.6 1.5 12 1.5 12s4 7 10.5 7c1.8 0 3.4-.5 4.8-1.3" /><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" /></>),
  logout: S(<><path d="M9 21H5a1.5 1.5 0 0 1-1.5-1.5v-15A1.5 1.5 0 0 1 5 3h4" /><path d="M16 17l5-5-5-5M21 12H9" /></>),
  image: S(<><rect x="3" y="4" width="18" height="16" rx="2" /><circle cx="8.5" cy="9.5" r="1.8" /><path d="m21 16-5-5-9 9" /></>),
  db: S(<><ellipse cx="12" cy="5.5" rx="8" ry="3" /><path d="M4 5.5v13c0 1.7 3.6 3 8 3s8-1.3 8-3v-13M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" /></>),
  leaf: S(<path d="M20.5 3.5C10 3.5 4 8.5 4 15.5c0 1.6.4 3 1 4.2C7 13.6 11.5 10 16 8.8 12 11 8.5 14.6 7 20.5c1 .6 2.3 1 3.8 1 7 0 9.7-7.4 9.7-18z" />, true),
  menu: S(<path d="M4 6.5h16M4 12h16M4 17.5h16" strokeWidth={2.2} />),
  mail: S(<><rect x="2.5" y="5" width="19" height="14" rx="2" /><path d="m3 6 9 7 9-7" /></>),
  lock: S(<><rect x="4.5" y="10.5" width="15" height="10.5" rx="2" /><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" /></>),
  refresh: S(<><path d="M20.5 12a8.5 8.5 0 1 1-2.5-6" /><path d="M20.5 3.5v5h-5" /></>),
  trash: S(<><path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13.5h9l1-13.5" /></>),
  file: S(<><path d="M6 2.5h8.5L19.5 7.5V21a.5.5 0 0 1-.5.5H6a.5.5 0 0 1-.5-.5V3a.5.5 0 0 1 .5-.5z" /><path d="M14 2.5V8h5.5" /></>),
  table: S(<><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M3 9.5h18M3 15h18M9 4v16M15 4v16" /></>),
  target: S(<><circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="5" /><circle cx="12" cy="12" r="1.5" fill="currentColor" /></>),
  cpu: S(<><rect x="6" y="6" width="12" height="12" rx="1.5" /><path d="M9.5 2.5V6M14.5 2.5V6M9.5 18v3.5M14.5 18v3.5M2.5 9.5H6M2.5 14.5H6M18 9.5h3.5M18 14.5h3.5" /></>),
};

export type IconName = keyof typeof I;

export const KPI_ICON: Record<string, keyof typeof I> = {
  bolt: "bolt", gauge: "gauge", thermometer: "thermo", droplet: "droplet", shield: "shield", dollar: "dollar", users: "users",
  rows: "rows", cart: "cart", box: "box", clock: "clock", activity: "activity", chart: "chart", layers: "layers", star: "star",
};

export function Logo({ size = 44 }: { size?: number }) {
  return (
    <svg className="brand-mark" viewBox="0 0 48 44" style={{ width: size, height: size * 0.9 }} aria-hidden="true">
      <defs>
        <linearGradient id="lg1" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#63b6ff" /><stop offset="1" stopColor="#1f63e6" /></linearGradient>
        <linearGradient id="lg2" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#8cc8ff" /><stop offset="1" stopColor="#2f7cf0" /></linearGradient>
      </defs>
      <path d="M17 2h13L15 42H2z" fill="url(#lg1)" />
      <path d="M34 2h13L32 42H19z" fill="url(#lg2)" />
      <path d="M5 20h38l-2 5H3z" fill="#0a1224" opacity=".9" />
    </svg>
  );
}
