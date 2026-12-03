import { Copy, FileJson, Info, Mail } from 'lucide-react'
import { toast } from 'sonner'
import type { DraftItem } from '../../lib/types'
import { Button } from '../ui/button'
import { Dialog } from '../ui/dialog'
import { Tip } from '../ui/tooltip'

const PURPOSE: Record<string, string> = {
  needs_info: 'Request for missing details',
  bank_verification: 'Bank change verification',
  duplicate_notice: 'Duplicate notice',
  rejection: 'Rejection notice',
  approval: 'ERP posting',
}

function copy(text: string) {
  navigator.clipboard.writeText(text).then(() => toast.success('Copied to clipboard'), () => toast.error('Copy failed'))
}

export function EmailDialog({ draft }: { draft: DraftItem }) {
  const full = `To: ${draft.to ?? ''}\nSubject: ${draft.subject ?? ''}\n\n${draft.body}`
  return (
    <Dialog
      wide
      title={PURPOSE[draft.purpose] ?? 'Vendor email'}
      description="Drafted for you to send. Nothing is sent automatically."
      trigger={<Button size="sm"><Mail /> {PURPOSE[draft.purpose] ?? 'Vendor email'}</Button>}
    >
      <div className="space-y-2 text-[13px]">
        <div className="flex items-center gap-2">
          <span className="w-16 text-muted">To</span>
          <span className="font-mono text-[12.5px]">{draft.to ?? 'No contact on file'}</span>
          <Tip content="Always the contact held in the vendor master — never an address printed on the invoice. A fraudster can print any address on a document; they can't change our master data.">
            <Info className="size-3.5 cursor-help text-muted" />
          </Tip>
        </div>
        <div className="flex items-center gap-2"><span className="w-16 text-muted">Subject</span><span className="font-medium">{draft.subject}</span></div>
        <pre className="mt-3 whitespace-pre-wrap rounded-md border border-line bg-paper p-4 font-sans text-[13px] leading-relaxed text-ink">{draft.body}</pre>
        <div className="flex justify-end pt-1">
          <Button variant="primary" size="sm" onClick={() => copy(full)}><Copy /> Copy email</Button>
        </div>
      </div>
    </Dialog>
  )
}

export function PayloadDialog({ draft }: { draft: DraftItem }) {
  return (
    <Dialog
      wide
      title="ERP posting payload"
      description="What would be posted to the ERP on approval. Payment always goes to the bank account in the vendor master."
      trigger={<Button size="sm"><FileJson /> ERP payload</Button>}
    >
      <pre className="max-h-[60vh] overflow-auto rounded-md border border-line bg-paper p-4 font-mono text-[11.5px] leading-relaxed text-ink-2 scrollbar-thin">{draft.body}</pre>
      <div className="flex justify-end pt-3">
        <Button variant="primary" size="sm" onClick={() => copy(draft.body)}><Copy /> Copy JSON</Button>
      </div>
    </Dialog>
  )
}
