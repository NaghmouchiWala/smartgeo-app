"use client"

import { TrendingUp } from "lucide-react"

export function StatBanner() {
  return (
    <div className="relative py-4 overflow-hidden">
      <div className="max-w-5xl mx-auto px-6 lg:px-8">
        <div className="relative">
          {/* Main stat display with gradient background */}
          <div className="relative bg-linear-to-r from-primary via-primary/95 to-primary/90 rounded-2xl p-8 shadow-2xl border border-primary/20 overflow-hidden">
            {/* Subtle animated background pattern */}
            <div className="absolute inset-0 opacity-10">
              <div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_50%,rgba(255,255,255,0.8),transparent_50%)]" />
              <div className="absolute top-0 left-1/4 w-96 h-96 bg-white/20 rounded-full blur-3xl animate-pulse" />
              <div className="absolute bottom-0 right-1/4 w-80 h-80 bg-white/10 rounded-full blur-3xl animate-pulse" style={{ animationDelay: "1s" }} />
            </div>
            
            <div className="relative flex flex-col md:flex-row items-center justify-center gap-6 text-center md:text-left">
              {/* Icon */}
              <div className="shrink-0">
                <div className="w-16 h-16 bg-white/20 backdrop-blur-sm rounded-2xl flex items-center justify-center border border-white/30 shadow-lg">
                  <TrendingUp className="w-8 h-8 text-white" strokeWidth={2.5} />
                </div>
              </div>
              
              {/* Main stat */}
              <div className="flex-1">
                <div className="space-y-1">
                  <div className="text-5xl md:text-6xl lg:text-7xl font-bold text-white tracking-tight leading-none">
                    <span className="inline-block animate-[pulse_3s_ease-in-out_infinite]" style={{ animationDelay: "0.5s" }}>
                      100,000
                    </span>
                    <span className="text-white/80">+</span>
                  </div>
                  <div className="text-lg md:text-xl lg:text-2xl font-semibold text-white/95 tracking-wide">
                    pages optimized
                  </div>
                </div>
              </div>
              
              {/* Divider */}
              <div className="hidden md:block w-px h-20 bg-white/30" />
              
              {/* Secondary message */}
              <div className="shrink-0">
                <div className="text-2xl md:text-3xl lg:text-4xl font-bold text-white tracking-tight">
                  Hours{" "}
                  <span className="inline-block relative">
                    <span className="relative z-10">not</span>
                    <span className="absolute inset-0 bg-white/20 -skew-x-12 rounded" />
                  </span>
                  {" "}weeks
                </div>
                <div className="text-sm md:text-base text-white/80 font-medium mt-1">
                  AI-powered optimization at scale
                </div>
              </div>
            </div>
          </div>
          
          {/* Subtle glow effect underneath */}
          <div className="absolute inset-0 bg-primary/20 blur-2xl -z-10 scale-95" />
        </div>
      </div>
    </div>
  )
}
