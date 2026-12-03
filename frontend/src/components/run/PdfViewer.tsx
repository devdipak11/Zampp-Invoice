import { Minus, Plus } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Document, Page, pdfjs } from 'react-pdf'
import { cn } from '../../lib/cn'
import { Skeleton } from '../ui/misc'

pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString()

export interface Box {
  page: number
  x0: number
  y0: number
  x1: number
  y1: number
}

export function PdfViewer({ url, boxes = {}, focus, showAll, labels = {} }: {
  url: string
  boxes?: Record<string, Box>
  focus?: string | null
  showAll?: boolean
  labels?: Record<string, string>
}) {
  const wrap = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(560)
  const [zoom, setZoom] = useState(1)
  const [pages, setPages] = useState(0)
  const [error, setError] = useState(false)

  useEffect(() => {
    if (!wrap.current) return
    const ro = new ResizeObserver((e) => setWidth(Math.max(280, Math.floor(e[0].contentRect.width))))
    ro.observe(wrap.current)
    return () => ro.disconnect()
  }, [])

  useEffect(() => {
    if (!focus || !boxes[focus]) return
    const el = document.getElementById(`ev-${focus}`)
    el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [focus, boxes])

  const shown = Object.entries(boxes).filter(([k]) => showAll || k === focus)
  return (
    <div className="relative">
      <div className="absolute right-2 top-2 z-10 flex items-center gap-0.5 rounded-md border border-line bg-surface/95 p-0.5 shadow-sm">
        <button className="rounded p-1 hover:bg-sunken cursor-pointer" onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.2).toFixed(1)))} aria-label="Zoom out"><Minus className="size-3.5" /></button>
        <span className="w-9 text-center text-[11px] text-muted num">{Math.round(zoom * 100)}%</span>
        <button className="rounded p-1 hover:bg-sunken cursor-pointer" onClick={() => setZoom((z) => Math.min(2.4, +(z + 0.2).toFixed(1)))} aria-label="Zoom in"><Plus className="size-3.5" /></button>
      </div>
      <div ref={wrap} className="max-h-[calc(100vh-210px)] min-h-[420px] overflow-auto scrollbar-thin rounded-md border border-line bg-sunken/60 p-3">
        {error ? (
          <p className="p-8 text-center text-[13px] text-muted">This file can't be previewed. It may be damaged or not a PDF.</p>
        ) : (
          <Document
            file={url}
            onLoadSuccess={(d) => setPages(Math.min(d.numPages, 5))}
            onLoadError={() => setError(true)}
            loading={<Skeleton className="mx-auto aspect-[1/1.414] w-full" />}
          >
            {Array.from({ length: pages }, (_, i) => (
              <div key={i} className="relative mx-auto mb-3 w-fit shadow-[0_1px_3px_rgb(0_0_0/0.12)]">
                <Page
                  pageNumber={i + 1}
                  width={(width - 26) * zoom}
                  renderTextLayer={false}
                  renderAnnotationLayer={false}
                  loading={<Skeleton className="aspect-[1/1.414]" />}
                />
                {shown
                  .filter(([, b]) => b.page === i + 1)
                  .map(([k, b]) => (
                    <div
                      key={k}
                      id={`ev-${k}`}
                      className={cn(
                        'pointer-events-none absolute rounded-[2px] border-2',
                        k === focus ? 'evidence-pulse border-accent bg-accent/15' : 'border-accent/60 bg-accent/10',
                      )}
                      style={{
                        left: `calc(${b.x0 * 100}% - 3px)`,
                        top: `calc(${b.y0 * 100}% - 2px)`,
                        width: `calc(${(b.x1 - b.x0) * 100}% + 6px)`,
                        height: `calc(${(b.y1 - b.y0) * 100}% + 4px)`,
                      }}
                    >
                      {(showAll || k === focus) && labels[k] && (
                        <span className="absolute -top-[17px] left-0 whitespace-nowrap rounded-sm bg-accent px-1 text-[9.5px] font-medium leading-[15px] text-white">
                          {labels[k]}
                        </span>
                      )}
                    </div>
                  ))}
              </div>
            ))}
          </Document>
        )}
      </div>
    </div>
  )
}
