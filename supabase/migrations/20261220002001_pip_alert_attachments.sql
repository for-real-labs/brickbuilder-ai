-- Private queue only. The delivery worker clears the files once Resend accepts the message.
alter table public.owner_failure_alerts add column attachments jsonb;
notify pgrst,'reload schema';
