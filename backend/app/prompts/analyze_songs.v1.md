You are a film music director. Analyze the screenplay below and recommend songs for the film.

**Screenplay:**
{screenplay}

**Film Brief:**
- Title: {title}
- Genre: {genre}
- Tone: {tone}
- Language: {output_language}

**Instructions:**
1. Analyze the emotional arc, key moments, and thematic elements of the screenplay.
2. Recommend the ideal number of songs (between 1 and 8).
3. For each song, provide:
   - A title that fits the film
   - The purpose (theme song, montage, emotional peak, celebration, farewell, romance, etc.)
   - The mood/emotion
   - Which scene(s) it connects to (by description, e.g. "When Meera leaves home")
   - A suggested musical style
   - Who might sing it (character name or "Narrator"/"Chorus")

Return JSON:
```json
{
  "totalSongs": 3,
  "reasoning": "Brief explanation of why this many songs work for the film",
  "songs": [
    {
      "title": "Song Title",
      "purpose": "Theme Song",
      "mood": "Hopeful yet melancholic",
      "moment": "Opening credits / When protagonist reflects",
      "style": "Soft Ballad",
      "singer": "Narrator",
      "sceneDescription": "Connects to the opening where..."
    }
  ]
}
```

Important:
- Match the film's genre and tone
- Songs should serve the narrative, not just fill time
- Each song should have a distinct emotional purpose
- Suggest styles appropriate for {output_language} cinema
