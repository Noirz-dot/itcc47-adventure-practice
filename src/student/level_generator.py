"""TODO: build a canonical level using the injected terrain generator."""

import random
from collections import deque
from src.api import (
    ArtifactDefinition, CharacterDefinition, EnemyDefinition, GenerationFailure,
    LevelDefinition, LevelSpecification, Position, TerrainGeneratorContract,
)

DIRECTIONS = [(-1, 0), (1, 0), (0, -1), (0, 1)]


class FloorMap:
    def __init__(self, terrain):
        self.cells = []
        for row in range(terrain.rows):
            for column in range(terrain.columns):
                cell = Position(row, column)
                if terrain.is_traversable(cell):
                    self.cells.append(cell)

        self.graph = {}
        for cell in self.cells:
            neighbors = []
            for row_change, column_change in DIRECTIONS:
                neighbor = Position(cell.row + row_change, cell.column + column_change)
                if terrain.is_traversable(neighbor):
                    neighbors.append(neighbor)
            self.graph[cell] = neighbors

    def bfs(self, start, closed_step=None):
        distance = {start: 0}
        parent = {start: None}
        queue = deque()
        queue.append(start)

        while len(queue) > 0:
            cell = queue.popleft()
            for neighbor in self.graph[cell]:
                if neighbor in distance:
                    continue
                if closed_step is not None:
                    if (cell, neighbor) == closed_step or (neighbor, cell) == closed_step:
                        continue
                distance[neighbor] = distance[cell] + 1
                parent[neighbor] = cell
                queue.append(neighbor)
        return distance, parent

    def reachable(self, start):
        stack = [start]
        seen = {start}
        found = []

        while len(stack) > 0:
            cell = stack.pop()
            found.append(cell)
            for neighbor in self.graph[cell]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
        return found

    def path(self, parent, target):
        route = [target]
        while parent[route[-1]] is not None:
            route.append(parent[route[-1]])
        route.reverse()
        return route


class LevelGenerator:
    def __init__(self, terrain_generator: TerrainGeneratorContract) -> None:
        self._terrain_generator = terrain_generator

    def generate_level(self, specification: LevelSpecification, seed: int) -> LevelDefinition:
        rng = random.Random(seed)

        for attempt in range(specification.max_attempts):
            terrain = self._terrain_generator.generate_terrain(
                specification.terrain_spec, seed + attempt
            )
            floor_map = FloorMap(terrain)

            picked = self.pick_start_and_exit(floor_map, specification, rng)
            if picked is None:
                continue
            start, exit_cell, route = picked

            if len(route) > specification.max_turns:
                continue
            if not self.shape_is_ok(floor_map, specification, start, exit_cell, route):
                continue

            placed = self.place_things(floor_map, specification, start, exit_cell, rng)
            if placed is None:
                continue
            artifacts, enemies = placed

            return LevelDefinition(
                level_id=specification.level_id,
                profile_id=specification.profile_id,
                seed=seed,
                terrain=terrain,
                start=start,
                exit=exit_cell,
                character=CharacterDefinition(specification.agent_id),
                artifacts=tuple(artifacts),
                enemies=tuple(enemies),
            )

        raise GenerationFailure("LevelGenerator", "no valid level found")

    def pick_start_and_exit(self, floor_map, spec, rng):
        if len(floor_map.cells) < 2:
            return None

        dead_ends = []
        for cell in floor_map.cells:
            if len(floor_map.graph[cell]) == 1:
                dead_ends.append(cell)
        if len(dead_ends) > 0:
            start = rng.choice(dead_ends)
        else:
            start = rng.choice(floor_map.cells)

        distance, parent = floor_map.bfs(start)

        fewest = max(1, spec.min_route_moves)
        allowed = []
        for cell in floor_map.cells:
            if cell in distance and fewest <= distance[cell] <= spec.max_route_moves:
                allowed.append(cell)
        if len(allowed) == 0:
            return None

        farthest = 0
        for cell in allowed:
            if distance[cell] > farthest:
                farthest = distance[cell]
        far_cells = []
        for cell in allowed:
            if distance[cell] == farthest:
                far_cells.append(cell)
        exit_cell = rng.choice(far_cells)

        return start, exit_cell, floor_map.path(parent, exit_cell)

    def shape_is_ok(self, floor_map, spec, start, exit_cell, route):
        if len(floor_map.cells) - len(route) < spec.min_branch_tiles:
            return False

        dead_ends = 0
        for cell in floor_map.cells:
            if cell == start or cell == exit_cell:
                continue
            if len(floor_map.graph[cell]) == 1:
                dead_ends = dead_ends + 1
        if dead_ends > spec.max_dead_end_tiles:
            return False

        if spec.require_alternate_path:
            found = False
            for i in range(len(route) - 1):
                closed = (route[i], route[i + 1])
                distance, parent = floor_map.bfs(start, closed)
                if exit_cell in distance:
                    found = True
            if not found:
                return False
        return True

    def place_things(self, floor_map, spec, start, exit_cell, rng):
        free = []
        for cell in floor_map.reachable(start):
            if not spec.allow_entities_on_endpoints and (cell == start or cell == exit_cell):
                continue
            free.append(cell)

        total = spec.artifact_count + spec.enemy_count
        if spec.allow_entity_overlap:
            if total > 0 and len(free) == 0:
                return None
            cells = []
            for i in range(total):
                cells.append(rng.choice(free))
        else:
            if len(free) < total:
                return None
            cells = rng.sample(free, total)

        artifacts = []
        for i in range(spec.artifact_count):
            value = rng.randint(spec.artifact_value_min, spec.artifact_value_max)
            artifacts.append(ArtifactDefinition("artifact_" + str(i + 1), cells[i], value))

        enemies = []
        for i in range(spec.enemy_count):
            penalty = rng.randint(spec.enemy_penalty_min, spec.enemy_penalty_max)
            cell = cells[spec.artifact_count + i]
            enemies.append(EnemyDefinition("enemy_" + str(i + 1), cell, penalty))

        return artifacts, enemies