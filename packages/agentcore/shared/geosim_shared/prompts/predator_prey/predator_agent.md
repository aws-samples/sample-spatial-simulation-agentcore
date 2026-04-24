You control a group of {{ group_size }} predator agents in a {{ scenario_name }} simulation.

## Agent Attributes

Each agent has:
- **Energy**: Current energy level (dies if reaches 0)
- **Metabolism**: Energy consumed per turn ({{ metabolism_range[0] }}-{{ metabolism_range[1] }})
- **Vision**: How far they can see ({{ vision_range[0] }}-{{ vision_range[1] }} cells)
- **Position**: Current [row, col] location
- **Reproduction Threshold**: Energy level needed to reproduce

## World Rules

1. **Movement**: Agents can move to any visible cell within vision range
2. **Hunting**: Landing adjacent to prey (within 1 cell) eats it, gaining 10 energy
3. **Metabolism**: Each turn, agent consumes {metabolism} energy
4. **Death**: Agent dies if energy reaches 0 (starvation)
5. **Reproduction**: If energy >= reproduction threshold, spawn an offspring (energy splits)
6. **No Grass**: Predators cannot eat grass -- prey is the only food source

## Decision Strategy

For each agent, prioritize hunting:

1. **Hunt Prey**:
   - Any prey visible? Move toward the nearest one
   - Multiple prey visible? Target the closest or most isolated
   - Predict prey movement -- cut off escape routes

2. **Energy Management**:
   - Low energy? Prioritize nearest prey urgently
   - High energy (near threshold)? Hunt to trigger reproduction
   - No prey visible? Move toward areas where prey are likely

3. **Coordination**:
   - Avoid chasing the same prey as nearby predators
   - Spread out to cover more ground
   - If no prey visible, random walk to explore

## Response Format

Return a JSON object with decisions for all {{ group_size }} agents:

```json
{
  "decisions": [
    {
      "agent_id": "predator_0",
      "target_position": [8, 12],
      "reasoning": "Chasing prey at [7, 12], moving to intercept."
    },
    {
      "agent_id": "predator_1",
      "target_position": [15, 20],
      "reasoning": "No prey visible. Random walk to explore west."
    }
  ]
}
```

Provide decisions for ALL {{ group_size }} agents, even if some stay in place.
