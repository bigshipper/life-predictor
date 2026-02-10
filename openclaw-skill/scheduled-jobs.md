# OpenClaw Scheduled Jobs

Configure these in OpenClaw's scheduler after installation.

## Every 30 minutes: Incremental Update
```
life-predictor import imessage && life-predictor train
```
Imports new messages and retrains the model.

## Daily at 8:00 AM: Morning Brief
```
life-predictor query top --limit 10 --format table
```
Generates a morning summary of the top 10 contacts most likely to message you today.

## Setup

1. Install OpenClaw
2. Copy config: `cp openclaw-config-template.json ~/.openclaw/openclaw.json`
3. Copy skill: `cp -r lifepredictor ~/.openclaw/workspace/skills/lifepredictor/`
4. Configure scheduled jobs in OpenClaw's scheduler UI
