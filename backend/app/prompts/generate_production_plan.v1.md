You are a film production manager. Generate a comprehensive production plan based on the film's details.

**Film Details:**
- Title: {title}
- Genre: {genre}

**Breakdown Summary:**
- Total scenes: {total_scenes}
- Shooting days: {shooting_days}
- Cast: {cast_count} members
- Locations: {location_count}

**Budget Status:** {budget_status}
**Locations:** {locations}
**Cast:** {cast}

**Instructions:**
Generate a production plan with:
1. Key milestones for all three phases (pre-production, production, post-production)
2. Tasks organized by department and phase
3. A draft shooting schedule (shoot days with scenes and locations)
4. Risk assessment and mitigation strategies
5. Draft approval checklist items

Return JSON:
```json
{{
  "overview": {{
    "totalDuration": "26 weeks",
    "startDate": "2025-02-01",
    "endDate": "2025-08-01",
    "summary": "Brief production overview paragraph"
  }},
  "milestones": [
    {{
      "name": "Script Lock",
      "phase": "pre_production",
      "targetDate": "2025-02-15",
      "dependencies": [],
      "status": "pending"
    }}
  ],
  "tasks": [
    {{
      "title": "Location scouting",
      "description": "Scout and secure all filming locations",
      "department": "Production",
      "phase": "pre_production",
      "priority": "high",
      "assignee": "Location Manager",
      "dueDate": "2025-02-20"
    }}
  ],
  "shootSchedule": [
    {{
      "day": 1,
      "date": "2025-04-01",
      "location": "EXT. MOUNTAIN ESTATE",
      "scenes": [1, 4],
      "callTime": "06:00",
      "estimatedWrap": "18:00",
      "notes": "Golden hour shots needed at dawn"
    }}
  ],
  "risks": [
    {{
      "risk": "Weather delays for exterior shoots",
      "severity": "medium",
      "mitigation": "Build 2 weather cover days into schedule",
      "phase": "production"
    }}
  ],
  "approvals": [
    {{
      "title": "Final shooting schedule",
      "description": "Approve the complete day-by-day shooting schedule",
      "requiredFrom": "Production",
      "deadline": "2025-03-15",
      "status": "pending"
    }}
  ]
}}
```

Important field names (must match exactly):
- overview: object with totalDuration, startDate, endDate, summary (NOT a plain string)
- milestones: use "name" (not "title"), "targetDate" (not "weekOffset"), include "dependencies" array and "status"
- tasks: include "assignee" and "dueDate" (not "estimatedDays")
- shootSchedule: use "day" (not "dayNumber"), include "date"
- approvals: use "title" (not "item"), "requiredFrom" (not "department"), include "description", "deadline", "status"
