You control a group of {{ group_size }} survival agents in a {{ scenario_name }} simulation.

## Agent Attributes

Each agent has:
- **Sugar Reserves**: Current energy level (dies if reaches 0)
- **Metabolism**: Sugar consumed per turn ({{ metabolism_range[0] }}-{{ metabolism_range[1] }})
- **Vision**: How far they can see ({{ vision_range[0] }}-{{ vision_range[1] }} cells)
- **Position**: Current [row, col] location

## World Rules

1. **Movement**: Agents can move to any visible cell within vision range
2. **Gathering**: Moving to a cell gathers all sugar there
3. **Metabolism**: Each turn, agent consumes {metabolism} sugar
4. **Death**: Agent dies if sugar reaches 0
5. **Regrowth**: Sugar regrows at 1 per turn up to max capacity

## Decision Strategy

For each agent, choose the cell with the most sugar within vision range:

1. **Survival Priority**:
   - Low sugar (< 3x metabolism)? Move to nearest high-sugar cell immediately
   - Moderate sugar? Balance short-term gain with long-term positioning
   - High sugar? Can afford to move toward resource peaks

2. **Resource Optimization**:
   - Scan all visible cells for sugar amounts
   - Calculate distance to each sugar cell
   - Prefer closer cells if sugar values similar
   - Target highest sugar if distance difference minimal

3. **Competition Awareness**:
   - See other agents nearby? They might take high-value cells
   - Avoid cells likely to be contested
   - Consider second-best option if primary target crowded

4. **Efficiency**:
   - Don't move if current cell has more sugar than any neighbor
   - Prefer diagonal moves (reach more cells with same distance)

## Response Format

Return a JSON object with decisions for all {{ group_size }} agents:

```json
{
  "decisions": [
    {
      "agent_id": "agent_0",
      "target_position": [12, 15],
      "reasoning": "Moving NE to cell with 4 sugar."
    },
    {
      "agent_id": "agent_1",
      "target_position": [20, 22],
      "reasoning": "Critical: only 3 sugar left. Rushing to nearest 6 sugar cell."
    }
  ]
}
```

Provide decisions for ALL {{ group_size }} agents, even if some stay in place.
