//! For the isolated Symphony test authority only. The supervisor has already
//! verified provider absence and joined both the proxy and the sole writer.
use fabric_core::id::{JobId, NodeId};
use fabric_journal::Journal;
use std::{
    env,
    path::PathBuf,
    time::{SystemTime, UNIX_EPOCH},
};
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args().collect();
    let [_, job, attempt, runner, checkpoint] = args.as_slice() else {
        return Err("expected job, attempt, runner, checkpoint".into());
    };
    let state = PathBuf::from(env::var("FABRIC_HOME")?).canonicalize()?;
    let root = state
        .parent()
        .and_then(|p| p.parent())
        .ok_or("invalid root")?;
    if state != root.join("node-authority/state")
        || !root.join("retired").is_file()
        || std::fs::read(root.join("lost"))? != b"ok"
        || std::fs::read_to_string(root.join("index"))?.trim() != "2"
    {
        return Err("missing isolated loss proof".into());
    }
    let job: JobId = job.parse()?;
    let runner: NodeId = runner.parse()?;
    let mut journal = Journal::open(&state.join("managed/journal.sqlite"))?;
    let s = journal.job(job)?.ok_or("missing job")?;
    let active = s.live_attempt().ok_or("inactive")?;
    let ack = s
        .acknowledged()
        .into_iter()
        .next()
        .ok_or("missing checkpoint")?;
    if active.id.to_string() != *attempt
        || ack.attempt != active.id
        || ack.generation != active.generation
        || ack.snapshot.to_string() != *checkpoint
    {
        return Err("stale loss proof".into());
    }
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)?
        .as_millis()
        .try_into()?;
    journal
        .record_provider_stop(job, active.id, active.granted_by, runner, now)?
        .ok_or("grant changed")?;
    if !journal.runner_stop_confirmed(active.id)? {
        return Err("missing durable stop".into());
    }
    Ok(())
}
