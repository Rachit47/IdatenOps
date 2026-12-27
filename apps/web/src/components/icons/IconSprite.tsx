import type { ReactNode } from "react";

/**
 * Shared inline SVG sprite extracted from 15-brand-vehicle-icon-kit-v2.html.
 * Mount once near the root so <Icon /> and <VehicleSilhouette /> reference symbols cleanly.
 */
export function IconSprite(): ReactNode {
  return (
    <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden="true">
      <defs>
        {/* Brand marks */}
        <symbol id="brand-idatenops" viewBox="0 0 64 64">
          <rect width="64" height="64" rx="16" fill="var(--brand-bg, #1B4FD6)" />
          <path
            d="M17.86 48.14A20 20 0 1 1 46.14 48.14"
            fill="none"
            stroke="var(--brand-fg, #fff)"
            strokeOpacity=".38"
            strokeWidth="4"
            strokeLinecap="round"
          />
          <path
            d="M17.86 48.14A20 20 0 0 1 41.08 16.18"
            fill="none"
            stroke="var(--brand-fg, #fff)"
            strokeWidth="4"
            strokeLinecap="round"
          />
          <circle cx="41.08" cy="16.18" r="3.6" fill="var(--brand-dot, #7FE0F5)" />
          <path
            d="M32 25v20M26.5 26.5h11M26.5 43.5h11"
            fill="none"
            stroke="var(--brand-fg, #fff)"
            strokeWidth="3"
            strokeLinecap="round"
          />
        </symbol>

        <symbol id="brand-savitar" viewBox="0 0 64 64">
          <circle cx="32" cy="32" r="31" fill="var(--savitar-bg, #0B6F8A)" />
          <g
            fill="none"
            stroke="var(--savitar-fg, #fff)"
            strokeWidth="3"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <circle cx="32" cy="32" r="8" />
            <path d="M41.9 41.9l3.5 3.5M32 46v5M22.1 41.9l-3.5 3.5M18 32h-5M22.1 22.1l-3.5-3.5M32 18v-5M41.9 22.1l3.5-3.5" />
            <path d="M46 26l6 6-6 6" stroke="var(--savitar-acc, #7FE0F5)" />
          </g>
          <circle cx="32" cy="32" r="3" fill="var(--savitar-acc, #BDEFFA)" />
        </symbol>

        {/* Vehicle body-type silhouettes (244 x 96 shared ground line) */}
        <symbol id="vehicle-hatchback" viewBox="0 0 244 96">
          <g fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round">
            <ellipse cx="104" cy="91" rx="90" ry="3.2" fill="currentColor" fillOpacity=".09" stroke="none" />
            <path d="M14 82 V54 C14 49 17 46 28 45.2 C37 36 48 23.5 64 21.2 C80 19.2 104 19.2 120 21 C134 24.5 150 38 164 45.5 C176 47 184 49 190 53 C194 56 194 62 193 68 V82 L172.6 82 A18.4 18.4 0 1 0 139.4 82 L56.6 82 A18.4 18.4 0 1 0 23.4 82 Z" fill="#fff" strokeWidth="2.2" />
            <path d="M44 34.3 L54 27.6 L67 24.1 L92 23 L92 45.2 L44 45.2 Z" fill="currentColor" fillOpacity=".14" strokeWidth="1.5" />
            <path d="M98 23 L121 24.9 L140 34.5 L161 45.2 L98 45.2 Z" fill="currentColor" fillOpacity=".14" strokeWidth="1.5" />
            <path d="M64 46 V80 M95 46 V80 M130 46 V78 M72 52 h8 M104 52 h8" strokeWidth="1.4" />
            <circle cx="40" cy="74.1" r="13.9" fill="currentColor" stroke="none" />
            <circle cx="40" cy="74.1" r="9.7" fill="#fff" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="40" cy="74.1" r="2.3" fill="currentColor" stroke="none" />
            <circle cx="156" cy="74.1" r="13.9" fill="currentColor" stroke="none" />
            <circle cx="156" cy="74.1" r="9.7" fill="#fff" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="156" cy="74.1" r="2.3" fill="currentColor" stroke="none" />
          </g>
        </symbol>

        <symbol id="vehicle-sedan" viewBox="0 0 244 96">
          <g fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round">
            <ellipse cx="118" cy="91" rx="104" ry="3.2" fill="currentColor" fillOpacity=".09" stroke="none" />
            <path d="M14 82 V52 C14 48 16 46 20 45.5 L68 45 L74 44.5 C86 40 95 27 110 22.5 C120 20.5 140 20.5 150 23.5 C164 29 174 40 184 45.5 C196 47 210 49 217 54 C221 57 222 63 221 69 V82 L194.9 82 A18.8 18.8 0 1 0 161.1 82 L77.9 82 A18.8 18.8 0 1 0 44.1 82 Z" fill="#fff" strokeWidth="2.2" />
            <path d="M80 44.5 L99 31.4 L112 25.4 L124 24.5 L124 44.5 Z" fill="currentColor" fillOpacity=".14" strokeWidth="1.5" />
            <path d="M132 24.5 L149 26.6 L168 38.7 L181 44.5 L132 44.5 Z" fill="currentColor" fillOpacity=".14" strokeWidth="1.5" />
            <path d="M84 45 V80 M128 45 V80 M156 45 V78 M104 51 h9 M138 51 h9" strokeWidth="1.4" />
            <circle cx="61" cy="73.8" r="14.2" fill="currentColor" stroke="none" />
            <circle cx="61" cy="73.8" r="9.9" fill="#fff" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="61" cy="73.8" r="2.3" fill="currentColor" stroke="none" />
            <circle cx="178" cy="73.8" r="14.2" fill="currentColor" stroke="none" />
            <circle cx="178" cy="73.8" r="9.9" fill="#fff" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="178" cy="73.8" r="2.3" fill="currentColor" stroke="none" />
          </g>
        </symbol>

        <symbol id="vehicle-suv" viewBox="0 0 244 96">
          <g fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round">
            <ellipse cx="112" cy="91" rx="100" ry="3.2" fill="currentColor" fillOpacity=".09" stroke="none" />
            <path d="M14 77.5 V50 C14 47 15.5 44 19 42 L34 17.5 C36 15 40 14.5 46 14.5 L124 14.5 C134 14.5 140 16 146 20 C158 29 168 36.5 178 41.5 L186 42.5 C198 43 204 45.5 207 50.5 C209.5 54 209.5 60 208.5 66 V77.5 L190.3 77.5 A21 21 0 1 0 149.7 77.5 L72.3 77.5 A21 21 0 1 0 31.7 77.5 Z" fill="#fff" strokeWidth="2.2" />
            <path d="M36 20.6 L46 17.8 L96 17.8 L96 41 L36 41 Z" fill="currentColor" fillOpacity=".14" strokeWidth="1.5" />
            <path d="M104 17.8 L131 18.2 L152 29.1 L175 41 L104 41 Z" fill="currentColor" fillOpacity=".14" strokeWidth="1.5" />
            <path d="M42 11.6 H126 M48 11.6 V14.5 M120 11.6 V14.5 M76 42 V75 M101 42 V75 M144 42 V75 M82 48 h8 M112 48 h8" strokeWidth="1.4" />
            <circle cx="52" cy="72" r="16" fill="currentColor" stroke="none" />
            <circle cx="52" cy="72" r="11.2" fill="#fff" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="52" cy="72" r="2.3" fill="currentColor" stroke="none" />
            <circle cx="170" cy="72" r="16" fill="currentColor" stroke="none" />
            <circle cx="170" cy="72" r="11.2" fill="#fff" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="170" cy="72" r="2.3" fill="currentColor" stroke="none" />
          </g>
        </symbol>

        <symbol id="vehicle-muv" viewBox="0 0 244 96">
          <g fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round">
            <ellipse cx="122" cy="91" rx="108" ry="3.2" fill="currentColor" fillOpacity=".09" stroke="none" />
            <path d="M14 80 V47 C14 43 15.5 41 20 38.5 L28.5 13.5 C30 10 34 7.5 42 7.5 L150 7.5 C158 7.5 163 9.5 168 14 C180 26 192 38 202 43 L207 43.5 C217 44 224 46 227 51 C229.5 54.5 229.5 60 228.5 66 V80 L199 80 A20.4 20.4 0 1 0 161 80 L75 80 A20.4 20.4 0 1 0 37 80 Z" fill="#fff" strokeWidth="2.2" />
            <path d="M26 31 L34 12 L83 10.8 L83 38.5 L26 38.5 Z" fill="currentColor" fillOpacity=".14" strokeWidth="1.5" />
            <path d="M91 10.8 L127 10.8 L127 38.5 L91 38.5 Z" fill="currentColor" fillOpacity=".14" strokeWidth="1.5" />
            <path d="M135 10.8 L159 12.2 L177 27.4 L196 38.5 L135 38.5 Z" fill="currentColor" fillOpacity=".14" strokeWidth="1.5" />
            <path d="M44 5 H146 M50 5 V7.5 M140 5 V7.5 M87 39 V78 M131 39 V78 M156 39 V78 M100 46 h8 M138 46 h8" strokeWidth="1.4" />
            <circle cx="56" cy="72.5" r="15.5" fill="currentColor" stroke="none" />
            <circle cx="56" cy="72.5" r="10.8" fill="#fff" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="56" cy="72.5" r="2.3" fill="currentColor" stroke="none" />
            <circle cx="180" cy="72.5" r="15.5" fill="currentColor" stroke="none" />
            <circle cx="180" cy="72.5" r="10.8" fill="#fff" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="180" cy="72.5" r="2.3" fill="currentColor" stroke="none" />
          </g>
        </symbol>

        {/* Complete v2 + core 24px vector icons */}
        <symbol id="icon-voice" viewBox="0 0 24 24"><rect x="9.2" y="3.5" width="5.6" height="9.5" rx="2.8"/><path d="M6.2 10.8a5.8 5.8 0 0 0 11.6 0"/><path d="M12 16.6V20.5M9.2 20.5h5.6"/><path d="M3.5 8.5a9.5 9.5 0 0 0 0 4.5M20.5 8.5a9.5 9.5 0 0 1 0 4.5"/></symbol>
        <symbol id="icon-speak" viewBox="0 0 24 24"><path d="M4.5 9.5h3.5l4.5-3.8v12.6L8 14.5H4.5a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1z"/><path d="M15.8 9.2a4.2 4.2 0 0 1 0 5.6"/><path d="M18.6 6.8a7.6 7.6 0 0 1 0 10.4"/></symbol>
        <symbol id="icon-tenant-shield" viewBox="0 0 24 24"><path d="M12 3l7.5 3.2v5.3c0 4.8-3.1 8-7.5 9.5-4.4-1.5-7.5-4.7-7.5-9.5V6.2z"/><path d="M12 3v18"/><circle cx="9.2" cy="11" r="1"/><circle cx="14.8" cy="11" r="1"/></symbol>
        <symbol id="icon-channel" viewBox="0 0 24 24"><path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 3.5V16H6.5A2.5 2.5 0 0 1 4 13.5z"/><path d="M9 10.2l2 2 4-4.2"/></symbol>
        <symbol id="icon-policy" viewBox="0 0 24 24"><path d="M5 4h10a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h10"/><circle cx="12" cy="9.5" r="1.6"/><path d="M12 11.1v1.4"/></symbol>
        <symbol id="icon-owner" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 12l4-3"/><path d="M12 4v2M4 12h2M18 12h2M12 18v2"/><circle cx="12" cy="12" r="1.4"/></symbol>
        <symbol id="icon-kill-switch" viewBox="0 0 24 24"><path d="M12 3v7"/><path d="M7.2 6.2a7.5 7.5 0 1 0 9.6 0"/></symbol>
        <symbol id="icon-mcp" viewBox="0 0 24 24"><rect x="3.5" y="7" width="7" height="10" rx="2"/><rect x="13.5" y="7" width="7" height="10" rx="2"/><path d="M10.5 10h3M10.5 14h3M7 10.5v3M17 10.5v3"/></symbol>
        <symbol id="icon-memory" viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="5.5" rx="2"/><rect x="4" y="13.5" width="16" height="5.5" rx="2"/><circle cx="8" cy="7.75" r="1"/><circle cx="8" cy="16.25" r="1"/><path d="M11.5 7.75h5M11.5 16.25h5"/></symbol>
        <symbol id="icon-command" viewBox="0 0 24 24"><rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M7.5 10l2.5 2-2.5 2M12.5 14h4"/></symbol>
        <symbol id="icon-portal" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 9h18M9 9v11M13 13h4M13 16h3"/></symbol>
        <symbol id="icon-publish" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M4.5 12h15M12 4a12 12 0 0 1 0 16M12 4a12 12 0 0 0 0 16"/></symbol>
        <symbol id="icon-media" viewBox="0 0 24 24"><rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="M4.5 16.5l4.5-4 3.5 3 2.5-2 4.5 3.5"/></symbol>
        <symbol id="icon-reschedule" viewBox="0 0 24 24"><path d="M20 11a8 8 0 0 0-14-4M4 4v3.5h3.5"/><path d="M4 13a8 8 0 0 0 14 4M20 20v-3.5h-3.5"/><path d="M12 8.5v3.5l2.5 1.5"/></symbol>
        <symbol id="icon-private-note" viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4"/><rect x="9.5" y="13" width="5" height="4" rx="1"/><path d="M10.7 13v-1.3a1.3 1.3 0 0 1 2.6 0V13"/></symbol>
        <symbol id="icon-verified-doc" viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4"/><path d="M9.5 12.5l1.6 1.6 3.4-3.6"/><path d="M9 17h6"/></symbol>
        <symbol id="icon-metrics" viewBox="0 0 24 24"><rect x="4.5" y="3.5" width="15" height="17" rx="2.5"/><path d="M8 8h8M8 12.5h2M12 12.5h4M8 16.5h2M12 16.5h4"/></symbol>
        <symbol id="icon-team" viewBox="0 0 24 24"><circle cx="9" cy="8" r="3"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0"/><circle cx="16.5" cy="9.5" r="2.3"/><path d="M15.5 19h5a4 4 0 0 0-3.5-3.9"/></symbol>
        <symbol id="icon-gauge" viewBox="0 0 24 24"><path d="M4 17a8 8 0 1 1 16 0"/><path d="M12 17l4-5"/><circle cx="12" cy="17" r="1"/></symbol>
        <symbol id="icon-review" viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="5.5"/><path d="M15 15l5 5M8.5 10.5h4"/></symbol>
        <symbol id="icon-trace" viewBox="0 0 24 24"><circle cx="6" cy="6" r="2"/><circle cx="18" cy="18" r="2"/><path d="M8 6h6a3 3 0 0 1 0 6h-4a3 3 0 0 0 0 6h6"/></symbol>
        <symbol id="icon-ledger" viewBox="0 0 24 24"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h3"/></symbol>
        <symbol id="icon-car" viewBox="0 0 24 24"><path d="M3 16v-4l2-4a2 2 0 0 1 2-1h10a2 2 0 0 1 2 1l2 4v4z"/><path d="M5 12h14"/><circle cx="7.5" cy="16.5" r="1.8"/><circle cx="16.5" cy="16.5" r="1.8"/></symbol>
        <symbol id="icon-key" viewBox="0 0 24 24"><circle cx="8" cy="12" r="4"/><path d="M12 12h9M18 12v3M21 12v2"/></symbol>
        <symbol id="icon-check" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></symbol>
        <symbol id="icon-close" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></symbol>
        <symbol id="icon-minus" viewBox="0 0 24 24"><path d="M7 12h10"/></symbol>
        <symbol id="icon-clock" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/></symbol>
        <symbol id="icon-hourglass" viewBox="0 0 24 24"><path d="M7 4h10M7 20h10M8 4v3l4 5-4 5v3M16 4v3l-4 5 4 5v3"/></symbol>
        <symbol id="icon-warning" viewBox="0 0 24 24"><path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/></symbol>
        <symbol id="icon-info" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 11v5M12 8h.01"/></symbol>
        <symbol id="icon-blocked" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M6.5 6.5l11 11"/></symbol>
        <symbol id="icon-unknown" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .8-1 1.7M12 16.5h.01"/></symbol>
        <symbol id="icon-search" viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="5.5"/><path d="M15 15l5 5"/></symbol>
        <symbol id="icon-filter" viewBox="0 0 24 24"><path d="M4 5h16l-6 8v6l-4-2v-4z"/></symbol>
        <symbol id="icon-refresh" viewBox="0 0 24 24"><path d="M20 11a8 8 0 0 0-14-4M4 4v3h3M4 13a8 8 0 0 0 14 4M20 20v-3h-3"/></symbol>
        <symbol id="icon-arrow-right" viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></symbol>
        <symbol id="icon-chevron-down" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></symbol>
        <symbol id="icon-external" viewBox="0 0 24 24"><path d="M14 4h6v6M20 4l-9 9M18 14v5H5V6h5"/></symbol>
        <symbol id="icon-calendar" viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/></symbol>
        <symbol id="icon-copy" viewBox="0 0 24 24"><rect x="9" y="9" width="10" height="11" rx="2"/><path d="M15 9V6a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></symbol>
        <symbol id="icon-plus" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></symbol>
        <symbol id="icon-lock" viewBox="0 0 24 24"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/><circle cx="12" cy="15.5" r="1"/></symbol>
        <symbol id="icon-shield-check" viewBox="0 0 24 24"><path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z"/><path d="M9 12l2 2 4-4"/></symbol>
        <symbol id="icon-pin" viewBox="0 0 24 24"><path d="M12 21s6-5.5 6-10a6 6 0 1 0-12 0c0 4.5 6 10 6 10z"/><circle cx="12" cy="11" r="2"/></symbol>
        <symbol id="icon-buyer" viewBox="0 0 24 24"><circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/></symbol>
        <symbol id="icon-upload" viewBox="0 0 24 24"><path d="M12 16V5M7.5 9.5L12 5l4.5 4.5"/><path d="M4 16.5v2A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5v-2"/></symbol>
        <symbol id="icon-send" viewBox="0 0 24 24"><path d="M4 12l16-7-4 14-4.5-4.5L4 12z"/><path d="M20 5l-8.5 9.5"/></symbol>
        <symbol id="icon-bell" viewBox="0 0 24 24"><path d="M6.5 16.5h11l-1.4-2.2V10a4.1 4.1 0 1 0-8.2 0v4.3z"/><path d="M10.2 19a2 2 0 0 0 3.6 0"/></symbol>
        <symbol id="icon-heart" viewBox="0 0 24 24"><path d="M12 19.5s-7-4.5-7-9.7A4.2 4.2 0 0 1 12 7a4.2 4.2 0 0 1 7 2.8c0 5.2-7 9.7-7 9.7z"/></symbol>
        <symbol id="icon-trash" viewBox="0 0 24 24"><path d="M5 7h14M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M7 7l1 12a1.5 1.5 0 0 0 1.5 1.5h5A1.5 1.5 0 0 0 16 19l1-12"/></symbol>
        <symbol id="icon-odometer" viewBox="0 0 24 24"><circle cx="12" cy="13" r="8"/><path d="M12 13l3-3M12 5v2M5 13h2M19 13h-2"/></symbol>
        <symbol id="icon-fuel" viewBox="0 0 24 24"><path d="M5 20V5a1 1 0 0 1 1-1h7a1 1 0 0 1 1 1v15M4 20h11M14 9h2a2 2 0 0 1 2 2v5a1.5 1.5 0 0 0 3 0V9l-3-3"/><path d="M7 8h5"/></symbol>
        <symbol id="icon-gearbox" viewBox="0 0 24 24"><circle cx="7" cy="6" r="2"/><circle cx="17" cy="6" r="2"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/><path d="M7 8v8M17 8v8M7 12h10"/></symbol>
        <symbol id="icon-steering" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2"/><path d="M4 12h6M14 12h6M12 14v6"/></symbol>
        <symbol id="icon-proposal" viewBox="0 0 24 24"><path d="M7 3h7l4 4v14H7zM14 3v4h4M10 13h5M10 17h5"/></symbol>
        <symbol id="icon-tool" viewBox="0 0 24 24"><path d="M14 6a4 4 0 0 0 4 5l-8 8a2 2 0 0 1-3-3l8-8a4 4 0 0 0-1-2z"/></symbol>
        <symbol id="icon-branch" viewBox="0 0 24 24"><circle cx="7" cy="6" r="2"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="9" r="2"/><path d="M7 8v8M17 11c0 4-10 2-10 5"/></symbol>
        <symbol id="icon-bay" viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M10 16V8h3a2.5 2.5 0 0 1 0 5h-3"/></symbol>
        <symbol id="icon-logout" viewBox="0 0 24 24"><path d="M10 5H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h4M15 8l4 4-4 4M9 12h10"/></symbol>
      </defs>
    </svg>
  );
}
