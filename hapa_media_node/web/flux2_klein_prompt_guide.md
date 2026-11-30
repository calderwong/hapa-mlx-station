# Flux 2 [Klein] Prompt Design Guide & Review Template

This guide distills the prompt design principles for the **Flux 2 [Klein]** architecture (4B and 9B variants) based on the official guidelines and local empirical benchmarks.

---

## Part 1: Distilled Prompting Principles

### 1. The Prompt Structure Hierarchy
Flux 2 Klein interprets prompts linearly. Always organize your prompt in this order:
1. **Subject Definition**: Concrete, specific language. Detail features, apparel, and attributes.
   * *Do:* `A professional architect in his 40s, with a salt-and-pepper beard, black-rimmed glasses, and a charcoal blazer.`
   * *Don't:* `A male architect.`
2. **Environmental Context**: Establish setting, atmosphere, spatial relationships, and lighting.
   * *Do:* `Standing in a sunlit modern studio, architectural blueprints and physical scale models visible on the table behind him, natural side-lighting filtering through large windows.`
   * *Don't:* `In his office.`
3. **Style & Mood**: Artistic direction and medium.
   * *Do:* `Commercial editorial photography, warm color palette, soft clean look.`
   * *Don't:* `A photorealistic image.`
4. **Technical & Camera Details**: Composition, lens properties, and rendering parameters.
   * *Do:* `Shallow depth of field, sharp focus on eyes, shot on 85mm lens, rule of thirds.`

### 2. Advanced Prompting Techniques
* **Natural Language Emphasis**: Klein does not support mathematical weights (e.g. `(subject:1.2)`). Use emphasis terms like:
  * *"Prominently featuring..."*
  * *"With particular attention to..."*
  * *"Especially detailed..."*
* **Targeted Negative Prompts**: Use negative prompts only to target specific failure modes rather than generic quality words:
  * *For portraits:* `distorted features, unnatural proportions, extra limbs, motion blur`
  * *For landscapes:* `oversaturated colors, artificial studio lighting, lens flare distortion`
* **Text Rendering**: Klein excels at text. For best results, specify:
  * Content inside double quotes: `"TEXT"`
  * Font style, placement, capitalization, and color.
  * *Example:* `A clean ceramic coffee mug with the text "CREATIVE" in bold sans-serif black letters centered on the side.`
* **Multi-Reference Editing**: For image-to-image/edit workflows combining multiple reference images:
  * Use clear spatial or stylistic mapping in the prompt pointing to the references.
  * *Example:* `A side-by-side double-panel comic showing the subject from the first image in the left panel, and the couple from the second image in the right panel.`

---

## Part 2: Agent Prompt Review Template

Before deploying any prompt to a Flux 2 Klein model, run the prompt through this checklist:

```markdown
### Flux 2 Klein Prompt Review Checklist

- [ ] **Prompt Length**: Is the prompt under 100 words? (Overloaded prompts dilute model focus).
- [ ] **Linear Hierarchy**: Does it follow `Subject -> Environment -> Style -> Technical` order?
- [ ] **Specificity Check**: Are generic terms like "person", "scene", or "things" replaced with specific descriptors?
- [ ] **Emphasis Check**: Are you using natural language emphasis instead of syntax weights (e.g. `(dog:1.3)`)?
- [ ] **No Style Conflicts**: Have you avoided combining contradictory terms (e.g. "photorealistic painting")?
- [ ] **No Vague Quality Words**: Have you deleted terms like "highly detailed", "4k", "photorealistic", "beautiful"?
- [ ] **Lighting & Composition**: Is there at least one specific lighting cue (e.g. "golden hour", "rim lighting") and one composition cue (e.g. "macro shot", "rule of thirds")?
- [ ] **Text Styling (If applicable)**: Is text explicitly formatted in double quotes with font/color/position?
```

---

## Part 3: Speeding Up Prompt Creation (How-To Tutorial)

### 1. The Seed-Lock Workflow (For Humans & Agents)
The absolute key to designing great prompts quickly is **Seed Lock isolation**:
1. Fix your generation `seed` to a constant value (e.g., `42`).
2. Make one discrete modification to the prompt at a time (e.g., change the lighting from `morning sunlight` to `neon blue studio lights`).
3. Generate and evaluate the change.
4. *Why this works:* It eliminates random seed variance, allowing you to see exactly how your prompt edits affect the image content and style.

### 2. Multi-Reference Tradeoffs & Guidelines
When using the edit model to combine multiple reference images:
* **Cost/Iteration Tradeoff**: Combining 2 reference images increases the generation time significantly (from **~20s** to **~73s** on 9B models) because sequence length increases with each encoded image.
* **Prototyping Strategy**: Use the 4B model (without LoRAs) for rapid layout drafts, then switch to the 9B model with LoRAs once the prompt is locked.

---

## Part 4: References
* **Witteveen & Andrews (2022)**: *"Investigating Prompt Engineering in Diffusion Models"* (arXiv:2211.15462) - demonstrating nouns/proper nouns exert the strongest influence on diffusion outputs.
* **Ho & Salimans (2022)**: *"Classifier-Free Diffusion Guidance"* (arXiv:2207.12598) - details how the guidance scale balances prompt alignment vs. diversity.
* **Official Guide**: [fal.ai Flux 2 Klein Prompt Guide](https://fal.ai/learn/devs/flux-2-klein-prompt-guide).
