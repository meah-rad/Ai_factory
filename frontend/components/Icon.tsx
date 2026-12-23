import type { SVGProps } from "react";

import type { NavIconName } from "@/lib/appNav";

type IconProps = SVGProps<SVGSVGElement> & {
  name: NavIconName | "menu" | "close" | "chevron" | "external" | "plus" | "refresh" | "search" | "play" | "stop" | "trash" | "logout" | "download";
};

/**
 * 单色线性图标（`currentColor` + 1.6 描边），与 15px 文字同高时最清楚。
 * 不引入图标库：图标数量很少，直接内联可以少一个依赖、也不用担心打包体积。
 */
export function Icon({ name, ...props }: IconProps) {
  const paths: Record<IconProps["name"], React.ReactNode> = {
    projects: (
      <>
        <path d="M3.5 7.5A2 2 0 0 1 5.5 5.5h3.2a2 2 0 0 1 1.5.7l1 1.2h6.3a2 2 0 0 1 2 2v6.1a2 2 0 0 1-2 2H5.5a2 2 0 0 1-2-2Z" />
        <path d="M3.5 10.5h15" />
      </>
    ),
    models: (
      <>
        <rect x="3.5" y="4.5" width="17" height="6" rx="1.6" />
        <rect x="3.5" y="13.5" width="17" height="6" rx="1.6" />
        <path d="M7 7.5h.01M7 16.5h.01" />
      </>
    ),
    agents: (
      <>
        <rect x="4" y="7" width="16" height="12" rx="2.5" />
        <path d="M9 13h.01M15 13h.01M9.5 16.5h5M12 7V4.5" />
      </>
    ),
    skills: (
      <>
        <path d="M5 4.5h9.5A2.5 2.5 0 0 1 17 7v12.5H7.5A2.5 2.5 0 0 1 5 17Z" />
        <path d="M8.5 8.5h5M8.5 12h5" />
      </>
    ),
    templates: (
      <>
        <rect x="4" y="4.5" width="16" height="15" rx="2" />
        <path d="M4 9.5h16M9.5 9.5v10" />
      </>
    ),
    market: (
      <>
        <path d="M4.5 9.5 6 4.5h12l1.5 5" />
        <path d="M4.5 9.5h15v9a1.5 1.5 0 0 1-1.5 1.5H6a1.5 1.5 0 0 1-1.5-1.5Z" />
        <path d="M9.5 20v-5h5v5" />
      </>
    ),
    graphs: (
      <>
        <circle cx="6" cy="6.5" r="2.2" />
        <circle cx="18" cy="6.5" r="2.2" />
        <circle cx="12" cy="17.5" r="2.2" />
        <path d="M8.2 6.5h7.6M7 8.4l3.9 7M17 8.4l-3.9 7" />
      </>
    ),
    analytics: (
      <>
        <path d="M4.5 19.5h15" />
        <path d="M7.5 16v-4M12 16V7M16.5 16v-6.5" />
      </>
    ),
    team: (
      <>
        <circle cx="9.5" cy="8.5" r="3" />
        <path d="M3.8 19.5a5.7 5.7 0 0 1 11.4 0" />
        <path d="M16 5.9a2.8 2.8 0 0 1 0 5.2M17.4 14.4a5.4 5.4 0 0 1 3 4.6" />
      </>
    ),
    audit: (
      <>
        <path d="M12 3.8 19 6.5v5.2c0 4.2-2.9 7-7 8.5-4.1-1.5-7-4.3-7-8.5V6.5Z" />
        <path d="m9 12 2.1 2.1L15.4 9.8" />
      </>
    ),
    refresh: <path d="M20 5v5h-5M4 19v-5h5M5 9a7.5 7.5 0 0 1 13-3l2 4M19 15a7.5 7.5 0 0 1-13 3l-2-4" />,
    search: <><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></>,
    play: <path d="m7 4 12 8-12 8Z" />,
    stop: <rect x="5" y="5" width="14" height="14" rx="2" />,
    trash: <path d="M3.5 6h17M9 6V3.5h6V6M6 6l1 14h10l1-14M10 10v6m4-6v6" />,
    logout: <path d="M11 4H5v16h6M10 12h11m-4-4 4 4-4 4" />,
    download: <path d="M12 3v12m0 0 4-4m-4 4-4-4M4 20h16" />,
    menu: <path d="M4 7h16M4 12h16M4 17h16" />,
    plus: <path d="M12 5.5v13M5.5 12h13" />,
    close: <path d="m6 6 12 12M18 6 6 18" />,
    chevron: <path d="m9.5 6 6 6-6 6" />,
    external: (
      <>
        <path d="M14 5h5v5" />
        <path d="M19 5 11 13" />
        <path d="M18.5 14.5V19h-13V6h4.5" />
      </>
    ),
  };

  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...props}
    >
      {paths[name]}
    </svg>
  );
}
