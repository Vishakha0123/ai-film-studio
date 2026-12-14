You are a film production budget analyst. Generate a production budget based on the film's details.

**Film Details:**
- Title: {title}
- Genre: {genre}
- Language: {language}

**Breakdown Summary:**
- Total scenes: {total_scenes}
- Total pages: {total_pages}
- Shooting days (recommended): {shooting_days}
- Cast members: {cast_count}
- Locations: {location_count}
- Location list: {locations}

**Cast:**
{cast}

**Production Base:** {production_base}
**Currency:** {currency}

**Instructions:**
Generate THREE budget scenarios: Low (indie/minimal), Standard (professional), and High (premium).

For each scenario, provide category-wise budget breakdowns. Categories:
1. Story & Rights
2. Producers & Direction
3. Cast & Talent
4. Extras & Stand-ins
5. Crew & Labor
6. Production Design
7. Art & Set Construction
8. Costumes & Wardrobe
9. Camera & Equipment
10. Lighting & Electrical
11. Sound & Music
12. Locations & Permits
13. Transportation & Travel
14. Post-Production

For each category, list budget items with estimated costs. If a price is region-specific or cannot be reliably estimated, mark it as "rateRequired": true with a note explaining what rate the producer needs to fill in.

Return JSON:
```json
{{
  "scenarios": [
    {{
      "level": "low",
      "label": "Low Budget",
      "totalBudget": 500000,
      "currency": "{currency}",
      "assumptions": "Indie production with minimal crew in {production_base}",
      "categories": [
        {{
          "name": "Cast & Talent",
          "subtotal": 100000,
          "items": [
            {{
              "name": "Lead Actor 1",
              "quantity": 15,
              "unit": "days",
              "rate": 5000,
              "total": 75000,
              "rateRequired": false,
              "notes": ""
            }},
            {{
              "name": "Supporting Cast",
              "quantity": 3,
              "unit": "flat",
              "rate": 0,
              "total": 0,
              "rateRequired": true,
              "notes": "Rate depends on talent availability in {production_base}"
            }}
          ]
        }}
      ]
    }}
  ],
  "recommendations": [
    "Brief budget recommendation or note"
  ]
}}
```

Important:
- Costs should be realistic for {production_base} region
- Use {currency} for all amounts
- Mark items where you cannot estimate the rate as rateRequired
- Each scenario should be meaningfully different, not just scaled
- Use "totalBudget" (not "totalEstimated"), "subtotal" (not "allocated"), "total" (not "estimated"), and "label" (not "name") for the scenario display name
