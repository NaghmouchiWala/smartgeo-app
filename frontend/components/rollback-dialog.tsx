"use client"

import { useState } from "react"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Loader2, AlertTriangle, Undo2 } from "lucide-react"
import { rollbackExecution } from "@/lib/executions-api"

interface RollbackDialogProps {
  projectId: string
  executionId: string | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onSuccess: () => void
}

export function RollbackDialog({
  projectId,
  executionId,
  open,
  onOpenChange,
  onSuccess
}: RollbackDialogProps) {
  const [isRollingBack, setIsRollingBack] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [conflict, setConflict] = useState(false)

  const handleRollback = async (force = false) => {
    if (!executionId) return
    
    setIsRollingBack(true)
    setError(null)
    setConflict(false)
    
    try {
      const result = await rollbackExecution(projectId, executionId, force)
      if (result.status === "ROLLBACK_CONFLICT") {
        setConflict(true)
        setError(result.error || "This page changed after SmartGEO published this update. Reverting now could overwrite newer edits.")
      } else if (result.status === "ROLLBACK_FAILED") {
        setError(result.error || "Failed to revert this change.")
      } else {
        onSuccess()
        onOpenChange(false)
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "An unexpected error occurred while reverting this change.")
    } finally {
      setIsRollingBack(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-106.25">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-destructive">
            <Undo2 className="h-5 w-5" />
            Revert published change
          </DialogTitle>
          <DialogDescription>
            Restore the previous WordPress value saved before this publish. If the field changed after SmartGEO published it, the rollback will stop for review.
          </DialogDescription>
        </DialogHeader>

        <Alert className="mt-4 tone-warn">
          <Undo2 className="h-4 w-4" />
          <AlertTitle>This updates the live site</AlertTitle>
          <AlertDescription>
            For a meta description, this restores the previous SEO meta description. If the previous value was empty, the field will be cleared.
          </AlertDescription>
        </Alert>

        {error && (
          <Alert variant="destructive" className="mt-4">
            <AlertTriangle className="h-4 w-4" />
            <AlertTitle>{conflict ? "Review required" : "Error"}</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <DialogFooter className="mt-4">
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={isRollingBack}>
            Cancel
          </Button>
          {conflict ? (
            <Button 
              variant="destructive" 
              onClick={() => handleRollback(true)} 
              disabled={isRollingBack}
            >
              {isRollingBack && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              Revert anyway
            </Button>
          ) : (
            <Button 
              variant="destructive" 
              onClick={() => handleRollback(false)} 
              disabled={isRollingBack}
            >
              {isRollingBack && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              Revert change
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
