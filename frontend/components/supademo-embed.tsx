import { AspectRatio } from "@/components/ui/aspect-ratio"

type SupademoEmbedProps = {
  src: string
  title: string
  ratio?: number
  maxViewportHeight?: string
}

/**
 * Widths of the skeleton bars, as percentages of the faux chart row. The values
 * are static so the loading state renders identically on server and client.
 */
const SKELETON_BARS = [38, 62, 46, 78, 54, 92, 48, 70, 58, 84, 44, 66]

/** Chart palette used for the accent bars in the loading state. */
const SKELETON_ACCENTS = ["var(--chart-2)", "var(--chart-3)", "var(--chart-5)"]

export function SupademoEmbed({
  src,
  title,
  ratio = 1.6,
  maxViewportHeight = "80vh",
}: SupademoEmbedProps) {
  return (
    <div
      className="relative isolate mx-auto w-full overflow-hidden rounded-[var(--r-3)] border border-hair bg-sunken"
      style={{ maxHeight: maxViewportHeight }}
    >
      <AspectRatio ratio={ratio}>
        {/* Dark loading state. Sits behind the frame and is covered as soon as
            the embed paints its own surface. Purely decorative. */}
        <div aria-hidden="true" className="absolute inset-0 z-0 overflow-hidden bg-sunken">
          {/* faux rail */}
          <div className="absolute inset-y-0 left-0 hidden w-[20%] flex-col gap-3 border-r border-hair bg-[rgb(var(--c-fg)/0.02)] p-4 sm:flex">
            <span className="h-1.5 w-12 rounded-full bg-[rgb(var(--c-chrome)/0.45)]" />
            {[68, 52, 74, 44, 60].map((width, index) => (
              <span
                key={width}
                className="h-1.5 rounded-full bg-[rgb(var(--c-fg)/0.07)]"
                style={{ width: `${width}%`, opacity: 1 - index * 0.12 }}
              />
            ))}
          </div>

          {/* faux header row */}
          <div className="absolute inset-x-0 top-0 flex items-center gap-3 border-b border-hair px-4 py-4 sm:left-[20%] sm:px-6">
            <span className="h-1.5 w-24 rounded-full bg-[rgb(var(--c-fg)/0.09)]" />
            <span className="ml-auto h-1.5 w-10 rounded-full bg-[rgb(var(--c-chrome)/0.35)]" />
          </div>

          {/* faux chart */}
          <div className="absolute right-[6%] bottom-[16%] left-[6%] flex h-[38%] items-end gap-[1.4%] sm:left-[26%]">
            {SKELETON_BARS.map((height, index) => (
              <span
                key={`${height}-${index}`}
                className="flex-1 rounded-t-[3px]"
                style={{
                  height: `${height}%`,
                  backgroundColor:
                    index % 4 === 3
                      ? SKELETON_ACCENTS[Math.floor(index / 4) % SKELETON_ACCENTS.length]
                      : "var(--live)",
                  opacity: index % 4 === 3 ? 0.28 : 0.16 + (height / 100) * 0.14,
                }}
              />
            ))}
          </div>

          {/* baseline hairline under the chart */}
          <span className="absolute right-[6%] bottom-[16%] left-[6%] h-px bg-[var(--hair)] sm:left-[26%]" />

          {/* slow sweep so the well reads as "loading", not "broken" */}
          <span className="pointer-events-none absolute inset-y-0 left-0 w-full bg-[linear-gradient(105deg,transparent_38%,rgb(var(--c-fg)/0.045)_50%,transparent_62%)] [animation:shimmer_3.2s_cubic-bezier(0.25,1,0.5,1)_infinite]" />
        </div>

        <iframe
          src={src}
          title={title}
          loading="lazy"
          allow="clipboard-write"
          allowFullScreen
          className="relative z-10 h-full w-full rounded-[var(--r-3)] border-0 bg-transparent"
          style={{ maxHeight: maxViewportHeight }}
        />
      </AspectRatio>
    </div>
  )
}
