-- A rejected approval needs a reason. The CHECK in 0001 lets a NULL reason pass, because SQLite
-- accepts a CHECK that evaluates to NULL; these triggers close that gap without a table rebuild.

CREATE TRIGGER approvals_reject_reason_insert BEFORE INSERT ON approvals
WHEN NEW.status = 'rejected' AND (NEW.reason IS NULL OR length(trim(NEW.reason)) = 0)
BEGIN
    SELECT RAISE(ABORT, 'a rejected approval needs a reason');
END;

CREATE TRIGGER approvals_reject_reason_update BEFORE UPDATE OF status, reason ON approvals
WHEN NEW.status = 'rejected' AND (NEW.reason IS NULL OR length(trim(NEW.reason)) = 0)
BEGIN
    SELECT RAISE(ABORT, 'a rejected approval needs a reason');
END;
