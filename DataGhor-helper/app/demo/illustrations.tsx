/** Small original illustrations, all in the same 180 × 146 projection. */
export type Picture = "store" | "gate" | "vault" | "truck" | "file" | "archive" | "external";

function Parcel({ x, y, size = 1 }: { x: number; y: number; size?: number }) {
  return <g transform={`translate(${x} ${y}) scale(${size})`}>
    <path fill="#efad55" d="M0 7 17 0l17 7v20l-17 7-17-7Z"/>
    <path fill="#ffdb93" d="M0 7 17 0l17 7-17 7Z"/>
    <path fill="#bb7535" d="M17 14 34 7v20l-17 7Z"/>
    <path fill="#fff2c6" d="m7 4 5-2 17 7v8l-5 2v-8Z"/>
    <path fill="#fdf7e7" d="m3 15 7 3v5l-7-3Z"/>
  </g>;
}

function Store() {
  return <>
    <path fill="#e8b29f" d="m20 99 84-28 59 23v8l-84 34-59-29Z"/>
    <path fill="#fae7dc" d="m20 99 86-33 57 28-84 34Z"/>
    <path fill="#dd987e" d="m30 46 54 17v56L30 98Z"/>
    <path fill="#fff3df" d="m84 61 67-28v59l-67 27Z"/>
    <path fill="#ffd7b8" d="m30 46 49-16 72 3-67 30Z"/>
    <path fill="#7d1d34" d="M24 33 97 8l60 20v11L82 67 24 45Z"/>
    <path fill="#e34a57" d="M24 33 97 8l60 20-75 27Z"/>
    <path fill="#fb7d71" d="M35 33 97 12l49 16-64 22Z"/>
    <path fill="#ad1b3e" d="m82 55 75-27v11L82 67Z"/>
    <path fill="#fff5e5" d="M38 58 72 70v30L38 87Z"/>
    <path fill="#4d6680" d="m42 64 26 9v20l-26-9Z"/>
    <path fill="#94c8db" d="m42 64 26 9-26 7Z"/>
    <path fill="#22445b" d="m93 77 22-9v39l-22 9Z"/>
    <path fill="#8ed2e4" d="m96 80 16-6v25l-16 6Z"/>
    <path fill="#498aa6" d="m96 104 16-26v21Z"/>
    <path fill="#32455e" d="m121 67 24-9v25l-24 9Z"/>
    <path fill="#92ccdc" d="m123 70 19-7v17l-19 8Z"/>
    <path fill="#fff" opacity=".5" d="m125 87 12-22 5-2-13 22Z"/>
    <path fill="#802039" d="m82 58 8 12v8l-9-6Z"/>
    {Array.from({length:8},(_,i)=><g key={i} transform={`translate(${82+i*9.35} ${55-i*3.4}) skewY(-20)`}>
      <path d="M0 0H9.55L17 17H7.5Z" fill={i%2?"#fc6363":"#fff8e8"}/>
      <path d="M7.5 17H17v3a4.75 4.75 0 0 1-9.5 0Z" fill={i%2?"#b92040":"#f7ddc1"}/>
    </g>)}
    <Parcel x={43} y={94} size={.86}/><Parcel x={24} y={96} size={.67}/>
    <path d="m146 98 3 13q6 4 12 0l2-13" fill="#c45e51"/>
    <ellipse cx="154" cy="97" rx="10" ry="6" fill="#338978"/>
    <ellipse cx="151" cy="92" rx="6" ry="10" fill="#62b68b"/>
    <ellipse cx="158" cy="91" rx="4" ry="12" fill="#1c795e" transform="rotate(26 158 91)"/>
  </>;
}

function Gate({ blocked }: { blocked: boolean }) {
  const deep=blocked?"#90203f":"#21478e", mid=blocked?"#c7384d":"#3069c9", top=blocked?"#ffad9d":"#9bc7ff";
  return <>
    {[0,1].map(n=><g key={n} transform={`translate(0 ${n*-12})`}>
      <path fill={deep} d="M24 102v9l67 26 65-26v-9Z"/>
      <path fill={mid} d="M24 102v9l67 26v-10Z"/>
      <path fill={top} d="m24 102 65-25 67 25-65 25Z"/>
      <path stroke="white" strokeWidth="2" opacity=".8" d="m35 109 16 6m5 2 4 1"/>
    </g>)}
    <path fill={deep} d="M49 32 94 8l44 19v35q-1 31-44 52l-9 3-6-14Z"/>
    <path fill={mid} d="M45 31Q70 25 86 11q16 14 42 20v29q0 35-42 57-41-20-41-57Z" stroke={top} strokeWidth="4"/>
    <path fill="#fff" opacity=".12" d="M49 34Q74 28 86 16v95Q49 92 49 60Z"/>
    <path fill="none" stroke="#fff" strokeOpacity=".5" strokeWidth="1.6" d="M55 39q18-5 31-16 13 11 32 16v21q0 26-32 45-31-19-31-45Z"/>
    {blocked?<path d="m72 50 28 28m0-28L72 78" fill="none" stroke="#fff" strokeWidth="8" strokeLinecap="round"/>:<g>
      <path d="M74 58v-7a12 12 0 0 1 24 0v7" fill="none" stroke="#fff" strokeWidth="6"/>
      <rect x="66" y="55" width="40" height="29" fill="#fff" rx="6"/>
      <path d="M86 69v6" stroke={deep} strokeWidth="4" strokeLinecap="round"/><circle cx="86" cy="67" r="4" fill={deep}/>
    </g>}
  </>;
}

function Vault() {
  return <>
    {[94,66,38].map((y,i)=><g key={y}>
      <path d={`M34 ${y}v20a52 18 0 0 0 104 0v-20Z`} fill="#176c69"/>
      <path d={`M34 ${y}v20q3 16 52 18v-25Z`} fill="#249f91"/>
      <path d={`M46 ${y+3}v21l13 4v-21Z`} fill="#45beaa"/>
      <ellipse cx="86" cy={y} rx="52" ry="18" fill={i===2?"#9be7cf":"#b8f3e6"}/>
      <ellipse cx="86" cy={y} rx="39" ry="12" fill="#68c8b4"/>
      <circle cx="111" cy={y+24} r="2.4" fill="#ebffe7"/><circle cx="120" cy={y+21} r="2.4" fill="#94efca"/>
    </g>)}
    <g transform="translate(103 75) skewY(-11)">
      <path d="M12 22V13a12 12 0 0 1 24 0v9" stroke="#073e45" strokeWidth="7" fill="none"/>
      <rect x="5" y="19" width="45" height="34" rx="6" fill="#b37327"/>
      <rect y="17" width="45" height="33" rx="5" fill="#ffca5f"/>
      <circle cx="22" cy="31" r="5" fill="#54382a"/><path stroke="#54382a" strokeWidth="5" d="M22 31v10"/>
    </g>
  </>;
}

function Truck(){
  return <>
    <path fill="#17384b" d="M19 87 126 66l42 30-33 25-116-26Z"/>
    <path fill="#27998d" d="m16 39 66 19v47L16 85Z"/>
    <path fill="#8ee1ca" d="m16 39 42-17 67 18-43 18Z"/>
    <path fill="#176460" d="m82 58 43-18v49l-43 16Z"/>
    <path d="m111 57 29 9 13 17 16 6v17l-35 15-45-14V65Z" fill="#128275"/>
    <path fill="#50c3ad" d="m89 65 28-12 30 10-29 11Z"/>
    <path fill="#85ddce" d="m118 74 29-11 13 18-30 13Z"/>
    <path fill="#20425b" d="m120 75 25-10 10 15-24 10ZM96 73l18 5 10 14-28-7Z"/>
    <path fill="#bae5e9" d="m132 88 13-22 10 14Z" opacity=".6"/>
    <path fill="#45bca8" d="m130 94 30-13 10 7-34 14Z"/>
    <path fill="#235269" d="m136 102 34-14v16l-34 15Z"/>
    <path stroke="#ffde81" strokeWidth="5" d="m140 106 7-3m14-6 6-3"/>
    {[39,111].map(x=><g key={x} transform={`translate(${x} ${x===39?96:114})`}>
      <ellipse rx="11" ry="14" cx="4" fill="#102f47"/><ellipse rx="11" ry="14" fill="#23445c"/><ellipse rx="5" ry="7" fill="#c1dee5"/>
    </g>)}
    <path d="m30 62 30 9m-23-16 27 8-8-10m8 10-9 6" stroke="#ecfff8" strokeWidth="4" strokeLinecap="round" fill="none"/>
    <Parcel x={8} y={94} size={.8}/>
  </>;
}

function FileBox({ archive, external }: { archive: boolean; external: boolean }){
  const base=external?"#7a5c97":archive?"#a66a37":"#207465";
  return <>
    <path d="M34 47 94 28l52 20v61l-61 23-51-23Z" fill={base}/>
    <path d="m34 47 54 19 58-18-51-21Z" fill="#15324a" opacity=".6"/>
    <g transform="translate(65 28) skewY(-16)">
      <path d="m-8 0 44-3 12 14v64h-56Z" fill="#c6d8e8"/>
      <path d="M0 5h42l14 14v60H0Z" fill="#fff" stroke="#9eb5c8" strokeWidth="2"/>
      <path d="M42 5v14h14Z" fill="#b9cce6"/>
      <path d="M10 28h34M10 37h28M10 46h34" stroke={base} strokeWidth="4" opacity=".75"/>
    </g>
    <path d="M34 47 87 66l59-18v61l-59 23-53-23Z" fill={base}/>
    <path d="M34 47 87 66v66l-53-23Z" fill="#fff" opacity=".22"/>
    <path d="m101 79 32-11v11l-32 11Z" fill="white"/>
    <path d={archive?"m47 72 20 30m0-23-20 16":external?"M49 97l20-15m-14-5 14 5-1 16":"m45 84 11 14 15-17"} fill="none" stroke="white" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round"/>
  </>;
}

export function Illustration({ kind, blocked=false }: { kind: Picture; blocked?: boolean }){
  return <svg viewBox="0 0 180 146" fill="none" aria-hidden="true">
    <ellipse cx="91" cy="121" rx="73" ry="18" fill="#273f69" opacity=".055"/>
    <ellipse cx="91" cy="121" rx="54" ry="11" fill="#273f69" opacity=".065"/>
    {kind==="store"?<Store/>:kind==="gate"?<Gate blocked={blocked}/>:kind==="truck"?<Truck/>:kind==="vault"?<Vault/>:
      <FileBox archive={kind==="archive"} external={kind==="external"}/>}
  </svg>;
}
