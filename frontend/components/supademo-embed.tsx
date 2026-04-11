import { AspectRatio } from "@/components/ui/aspect-ratio"

type SupademoEmbedProps = {
  src: string
  title: string
  ratio?: number
  maxViewportHeight?: string
}

export function SupademoEmbed({
  src,
  title,
  ratio = 1.6,
  maxViewportHeight = "80vh",
}: SupademoEmbedProps) {
  return (
    <div
      className="mx-auto w-full overflow-hidden rounded-[28px] border border-slate-200/80 bg-white shadow-[0_36px_100px_-48px_rgba(15,23,42,0.45)] ring-1 ring-slate-950/5"
      style={{ width: `min(100%, calc(${maxViewportHeight} * ${ratio}))` }}
    >
      <div className="flex items-center justify-between gap-3 border-b border-slate-200/80 bg-slate-50/90 px-4 py-3 sm:px-5">
        <div className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-full bg-rose-400" />
          <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
          <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
        </div>
        <p className="max-w-[82%] truncate text-sm font-medium text-slate-600 sm:text-[15px]">
          {title}
        </p>
        <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
      </div>

      <div className="p-2 sm:p-3">
        <AspectRatio ratio={ratio}>
          <iframe
            src={src}
            title={title}
            loading="lazy"
            allow="clipboard-write"
            allowFullScreen
            className="h-full w-full rounded-[22px] border-0 bg-white"
            style={{ maxHeight: maxViewportHeight }}
          />
        </AspectRatio>
      </div>
    </div>
  )
}
