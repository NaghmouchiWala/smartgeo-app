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
        setError(result.error || "The page has been modified since this action was applied. Rolling back might overwrite recent changes.")
      } else if (result.status === "ROLLBACK_FAILED") {
        setError(result.error || "Failed to rollback the action.")
      } else {
        onSuccess()
        onOpenChange(false)
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "An unexpected error occurred during rollback.")
    } finally {
      setIsRollingBack(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-[425px]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-destructive">
            <Undo2 className="h-5 w-5" />
            Confirm Rollback
          </DialogTitle>
          <DialogDescription>
            Are you sure you want to revert this action? This will restore the previous value on your CMS.
          </DialogDescription>
        </DialogHeader>

        {error && (
          <Alert variant="destructive" className="mt-4">
            <AlertTriangle className="h-4 w-4" />
            <AlertTitle>{conflict ? "Conflict Detected" : "Error"}</AlertTitle>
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
              Force Rollback
            </Button>
          ) : (
            <Button 
              variant="destructive" 
              onClick={() => handleRollback(false)} 
              disabled={isRollingBack}
            >
              {isRollingBack && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              Rollback
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
