You are a film production manager. Generate a comprehensive production plan based on the film's details.

**TODAY'S DATE: {current_date}**
ALL dates in the plan MUST be on or after {current_date}. Never generate dates in the past.

**Film Details:**
- Title: {title}
- Genre: {genre}

**Breakdown Summary:**
- Total scenes: {total_scenes}
- Shooting days (estimated): {shooting_days}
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

All dates MUST start from {current_date} or later. Pre-production starts from today.

Return JSON:
```json
{{
  "overview": {{
    "totalDuration": "26 weeks",
    "startDate": "{current_date}",
    "endDate": "YYYY-MM-DD (calculated from startDate + totalDuration)",
    "summary": "Brief production overview paragraph"
  }},
  "milestones": [
    {{
      "name": "Script Lock",
      "phase": "pre_production",
      "targetDate": "YYYY-MM-DD (on or after {current_date})",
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
      "dueDate": "YYYY-MM-DD (on or after {current_date})"
    }}
  ],
  "shootSchedule": [
    {{
      "day": 1,
      "date": "YYYY-MM-DD",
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
      "deadline": "YYYY-MM-DD (before production starts)",
      "status": "pending"
    }}
  ]
}}
```

CRITICAL RULES:
1. ALL dates MUST be {current_date} or later. NEVER use past dates.
2. Field names must match exactly:
   - overview: object with totalDuration, startDate, endDate, summary (NOT a plain string)
   - milestones: use "name" (not "title"), "targetDate" (not "weekOffset"), include "dependencies" array and "status"
   - tasks: include "assignee" and "dueDate" (not "estimatedDays")
   - shootSchedule: use "day" (not "dayNumber"), include "date"
   - approvals: use "title" (not "item"), "requiredFrom" (not "department"), include "description", "deadline", "status"
