import React from 'react';

// Keep the card behind the top plate as it slides into the slot.
export function BrickReader({ paid }: { paid: boolean }) {
  return <svg className="brick-reader" viewBox="0 0 300 290" aria-hidden="true">
    <defs>
      <linearGradient id="reader-red" x2=".85" y2="1">
        <stop stopColor="#ff7160"/><stop offset=".38" stopColor="#ff4234"/><stop offset="1" stopColor="#ec251b"/>
      </linearGradient>
      <linearGradient id="reader-base">
        <stop stopColor="#a51c14"/><stop offset=".09" stopColor="#d6271c"/><stop offset=".9" stopColor="#bd1d13"/><stop offset="1" stopColor="#87140d"/>
      </linearGradient>
      <linearGradient id="reader-gold" x2=".6" y2="1">
        <stop stopColor="#fff091"/><stop offset=".5" stopColor="#ffcc20"/><stop offset="1" stopColor="#ffa400"/>
      </linearGradient>
      <linearGradient id="reader-screen" x2=".5" y2="1">
        <stop stopColor="#394259"/><stop offset="1" stopColor="#131927"/>
      </linearGradient>
      <filter id="reader-shadow" x="-50%" y="-100%" width="200%" height="300%"><feGaussianBlur stdDeviation="9"/></filter>
      <g id="reader-brick" fill="currentColor">
        <path d="M0 0l30-6 12 6v15l-30 7-12-7z"/>
        <path d="M0 0l12 6v16L0 15z" fill="#000" opacity=".2"/>
        <path d="M0 0l30-6 12 6-30 6z" fill="white" opacity=".28"/>
        {[14, 28].map(x => <g key={x} transform={`translate(${x} ${x === 14 ? 1 : -2})`}>
          <rect x="-5" y="-4" width="10" height="6" rx="2"/>
          <ellipse cy="-4" rx="5" ry="2.5"/>
          <ellipse cy="-4" rx="5" ry="2.5" fill="white" opacity=".4"/>
        </g>)}
      </g>
      <g id="reader-stud">
        <ellipse cy="6" rx="12" ry="10" fill="#780900" opacity=".45"/>
        <rect x="-11" y="-8" width="22" height="21" rx="10" fill="currentColor"/>
        <ellipse rx="11" ry="9.5" fill="white" opacity=".24"/>
        <path d="M-10 1A10 9 0 0 1 8 -5" fill="none" stroke="white" strokeOpacity=".5" strokeWidth="1.6"/>
      </g>
    </defs>
    <ellipse cx="150" cy="261" rx="74" ry="9" fill="#41210e" opacity=".22" filter="url(#reader-shadow)"/>
    <g transform="rotate(10 150 155)">
      <g className="reader-body">
        <rect x="73" y="93" width="154" height="164" rx="19" fill="url(#reader-base)"/>
        <rect x="73" y="82" width="154" height="160" rx="19" fill="url(#reader-red)" stroke="#d02c20"/>
        <path d="M75 137h150M75 208h150" stroke="#ab1910" opacity=".6"/>
        <rect x="83" y="91" width="134" height="11" rx="5" fill="#821713"/>
        <g className="reader-card">
          <rect x="91" y="35" width="118" height="83" rx="10" fill="#a76100"/>
          <rect x="91" y="32" width="118" height="83" rx="10" fill="url(#reader-gold)" stroke="#efae00"/>
          <path d="M94 38Q96 33 104 33H198" fill="none" stroke="#fff4b9" strokeWidth="2"/>
          <path d="M150 33h30l-51 77h-30z" fill="#fff" opacity=".19"/>
          <rect x="104" y="47" width="21" height="16" rx="4" fill="#fff2bb" stroke="#c28b22"/>
          <path d="M104 55h21m-14-8v16m7-16v16" stroke="#c28b22"/>
          <circle cx="179" cy="55" r="10" fill="#ff5127"/><circle cx="190" cy="55" r="10" fill="#fff" opacity=".75"/>
          <path d="M106 78h13m9 0h13m9 0h13m9 0h13" stroke="#855418" strokeWidth="4" strokeLinecap="round"/>
        </g>
        <rect x="78" y="98" width="144" height="132" rx="10" fill="url(#reader-red)"/>
        <path d="M85 99h130" stroke="#ff9588" strokeWidth="2"/>
        <rect x="86" y="108" width="128" height="78" rx="11" fill="#aa1810"/>
        <rect x="86" y="105" width="128" height="77" rx="11" fill="url(#reader-screen)" stroke="#161623"/>
        <path d="M97 107h51l-48 72h-3q-9 0-9-9v-54q0-9 9-9" fill="white" opacity=".055"/>
        <g transform="translate(150 144)">
          {paid ? <g className="reader-check"><circle r="25" fill="#43df96"/>
            <path d="M-11 0l8 8L12-8" fill="none" stroke="#103329" strokeLinecap="round" strokeLinejoin="round" strokeWidth="5"/>
          </g> : <g fill="none" strokeWidth="5">
            <circle r="21" stroke="#ffffff26"/>
            <circle className="reader-ring" r="21" stroke="#ff6154" strokeLinecap="round" strokeDasharray="77 55"/>
          </g>}
        </g>
        {[99, 133, 167, 201].map((x, i) => <use key={x} href="#reader-stud" x={x} y="210" color={['#c51a13','#c51a13','#fbaa00','#00aa65'][i]}/>)}
      </g>
    </g>
    <g className="reader-bricks">
      <use href="#reader-brick" transform="translate(13 123) rotate(-16)" color="#1976ed"/>
      <use href="#reader-brick" transform="translate(255 143) rotate(34) scale(.85)" color="#ffba00"/>
      <use href="#reader-brick" transform="translate(32 225) rotate(42) scale(.68)" color="#20bc7c"/>
    </g>
    {paid && <g className="reader-sparks" strokeWidth="7" strokeLinecap="round">
      <path d="M69 86l-10-7m180 102 12 8" stroke="#ffc329"/>
      <path d="M70 62l-5-13m192 76 12-6" stroke="#4589ff"/>
      <path d="M37 163l-11 4m222-86 7-11" stroke="#ff5140"/>
      <circle cx="27" cy="198" r="5" fill="#21bd80"/><circle cx="236" cy="43" r="5" fill="#21bd80"/>
    </g>}
  </svg>;
}
