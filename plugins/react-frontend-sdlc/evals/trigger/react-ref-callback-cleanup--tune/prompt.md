---
tags: [trigger, capability, skill-react-ref-callback-cleanup]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We're on React 19. A consumer passes `ref={node => { observer.observe(node); return () => observer.disconnect(); }}` to our `Card`, and disconnect never runs on unmount. `Card` merges that ref with its own.
