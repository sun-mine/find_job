<#macro icon key>
<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path d="${{
        'search':'M17 17l5 5M19 11a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
        'city':'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
        'calendar':'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M3 10h18M8 3v4m8-4v4M8 15h1m3 0h1m3 0h1',
        'case':'M5 7h14q2 0 2 2v9q0 2-2 2H5q-2 0-2-2V9q0-2 2-2M8 7V4h8v3M3 12q9 3 18 0M12 13v3',
        'company':'M2 21h20M5 21V4h10v17m0-12h5v12M8 8h3m-3 4h3m-3 4h3',
        'resume':'M14 3H5v18h14V8l-5-5v5h5M9 12h6m-6 4h5',
        'exit':'M10 3H4v18h6m-1-9h12m-5-5 5 5-5 5',
        'close':'M5 5l14 14M5 19 19 5',
        'arrow':'M9 5l7 7-7 7',
        'spark':'M10 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9ZM19 2v6m-3-3h6',
        'upload':'M12 16V3M6 9l6-6 6 6M3 15v6h18v-6'
    }[key]}"/>
</svg>
</#macro>

<#macro brand >
<a class="brand" href="/">
    <svg viewBox="0 0 40 40" width="36" height="36" aria-hidden="true">
        <path fill="#1459dc" d="M1 15 38 3 24 37l-8-14L35 6 12 20Z"/>
        <path fill="#13b0a5" d="M12 23v12l6-6Z"/>
    </svg>
    互联网招聘
</a>
</#macro>

<#macro scenery >
<svg class="scenery" viewBox="0 0 720 220" fill="none" aria-hidden="true">
    <defs>
        <linearGradient id="tower" x2="0" y2="1">
            <stop stop-color="#78aeef"/><stop offset="1" stop-color="#c3ddff"/>
        </linearGradient>
        <linearGradient id="wing" x2="1" y2=".7">
            <stop stop-color="#348aff"/><stop offset="1" stop-color="#0c45c6"/>
        </linearGradient>
        <pattern id="windows" width="9" height="8" patternUnits="userSpaceOnUse">
            <rect width="4" height="4" fill="#fff" opacity=".6"/>
        </pattern>
    </defs>
    <circle cx="557" cy="88" r="48" fill="#ffcd72"/>
    <path fill="#fff" opacity=".85" d="M78 112q4-10 19-11c6-23 49-28 60-4q22 0 26 15ZM437 74q6-8 20-7c9-21 35-17 42-4q19-1 24 11ZM591 49q4-5 15-6c10-21 34-22 42-7q12-3 26 13Z"/>
    <path fill="#bbd9ff" d="M0 220q145-95 268-54c84-31 139 8 211-25s148-59 241-35v114Z"/>
    <path fill="#d4eaff" d="M0 220q56-60 195-41t219 1q180-53 306-22v62Z"/>
    <g fill="url(#tower)">
        <path d="M208 220v-48h19v-31h52v79ZM286 220v-61h18v-14h23v75ZM379 220v-91h33v91ZM415 220v-76h24v-37h32v113ZM531 220v-98h21V97h24v123ZM628 220v-93h21v-18h26v111ZM673 220v-68h47v68Z"/>
        <path d="M480 220V89l14-31 19 29 4 133ZM585 220V91l33-20v149Z"/>
    </g>
    <path stroke="#78aeef" stroke-width="3" d="M494 59V30M340 166v-61"/>
    <path fill="#5797e8" d="M340 115l-9 72-8 33h33l-8-33Z"/>
    <circle cx="340" cy="149" r="9" fill="#5797e8"/>
    <path fill="#548fe4" d="M364 220v-54h27v54ZM466 220v-65h34v65ZM540 220v-79h38v79ZM618 220v-53h36v53Z"/>
    <path fill="url(#windows)" d="M230 144h40v71h-40ZM490 89h18v50h-18ZM591 96h23v66h-23ZM540 144h38v70h-38ZM466 160h34v55h-34ZM623 169h26v50h-26Z"/>
    <path d="M10 163C90 179 185 120 149 84c-40-40-78 44 11 46 47 1 93-21 141-52" stroke="#3474cd" stroke-width="2" stroke-dasharray="6 7" stroke-linecap="round"/>
    <g transform="translate(270 17) rotate(-7 70 50)">
        <path fill="url(#wing)" d="M0 24 158 2 66 51Z"/>
        <path fill="#133c9b" d="M66 51 61 88 158 2Z"/>
        <path fill="#74aeff" d="M61 88 73 56 158 2Z"/>
        <path fill="url(#wing)" d="M73 56 158 2 115 101Z"/>
        <path fill="#fff" d="M0 24 158 2 45 18ZM73 56 158 2 76 59Z" opacity=".8"/>
    </g>
    <path d="M190 49h16m-8-8v16m246 45h10m-5-5v10M697 77h10m-5-5v10" stroke="#5496ed" stroke-width="3" stroke-linecap="round"/>
</svg>
</#macro>
