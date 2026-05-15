# Conductor Merge Flow

How conductor merges a workspace branch back into the base branch.

```mermaid
flowchart TD
    User([User presses m]) --> action_merge

    action_merge{Workspace status?}
    action_merge -->|RUNNING| BlockToast[Toast: stop session first]
    action_merge -->|MERGE_CONFLICT| CheckStale{Conflicts still exist?}
    action_merge -->|other| ConfirmModal[ConfirmModal: merge into base?]

    CheckStale -->|yes| OpenConflictModal
    CheckStale -->|no — stale status| CompleteMerge

    ConfirmModal -->|cancelled| Done([end])
    ConfirmModal -->|confirmed| merge_to_base

    subgraph session_mgr.merge
        merge_to_base[worktree_mgr.merge_to_base]

        merge_to_base --> AlreadyMerging{Merge already in progress?}
        AlreadyMerging -->|yes| AbortedResult[MergeResult aborted=True]

        AlreadyMerging -->|no| CheckMainClean{Main repo clean?}
        CheckMainClean -->|dirty| AbortedResult

        CheckMainClean -->|clean| CheckWorktreeClean{Worktree clean?}
        CheckWorktreeClean -->|dirty| AbortedResult

        CheckWorktreeClean -->|clean| GitCheckout[git checkout base-branch]
        GitCheckout --> GitMergeNoFF["git merge --no-ff branch -m 'Merge branch'"]

        GitMergeNoFF -->|exit 0| SuccessResult[MergeResult success=True]
        GitMergeNoFF -->|exit ≠ 0| DetectConflicts{Unmerged files?}

        DetectConflicts -->|yes| ConflictResult["MergeResult conflicts=[files]"]
        DetectConflicts -->|no| GitMergeAbort[git merge --abort]
        GitMergeAbort --> AbortedResult
    end

    SuccessResult --> SetDONE[workspace.status = DONE]
    SetDONE --> Persist[persist state]
    Persist --> SuccessToast[Toast: merged]

    ConflictResult --> SetMERGE_CONFLICT[workspace.status = MERGE_CONFLICT]
    SetMERGE_CONFLICT --> Persist2[persist state]
    Persist2 --> OpenConflictModal

    AbortedResult --> WarnToast[Toast: warning message]

    subgraph MergeConflictModal
        OpenConflictModal[Show conflicted files list]
        OpenConflictModal --> UserChoice{User action}
        UserChoice -->|Abort| abort_merge
        UserChoice -->|Open editor| OpenEditor[spawn $EDITOR on conflict files]
        UserChoice -->|Complete| complete_merge
        OpenEditor --> OpenConflictModal
    end

    subgraph abort_merge
        AbortCheck{Merge in progress?}
        AbortCheck -->|no| NoOpResult[MergeResult failed]
        AbortCheck -->|yes| GitAbort[git merge --abort]
        GitAbort --> ResetIDLE[workspace.status = IDLE]
    end

    subgraph complete_merge
        MarkerCheck{Files with conflict markers?}
        MarkerCheck -->|yes| ReOpenModal[re-open MergeConflictModal]
        MarkerCheck -->|no| GitAddAll[git add -A]
        GitAddAll --> UnmergedCheck{Still unmerged files?}
        UnmergedCheck -->|yes| ReOpenModal
        UnmergedCheck -->|no| GitCommit["git commit --no-edit -m 'Merge branch'"]
        GitCommit --> CompleteMerge[MergeResult success=True]
        CompleteMerge --> SetDONE2[workspace.status = DONE]
    end
```

## Key invariants

- **Main repo must be clean** before merge starts — prevents clobbering uncommitted work.
- **Worktree must be clean** — only committed checkpoints get merged; in-progress agent work is left safe.
- **`--no-ff`** is always used so the merge appears as a discrete commit in history.
- **Conflict markers are checked** before `complete_merge` stages files — prevents silently committing `<<<<<<<` markers.
- **`MERGE_CONFLICT` status** floats the workspace to the top of the attention-sorted sidebar so it's impossible to miss.
