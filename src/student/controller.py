"""TODO: select one public action from each immutable world observation."""

from abc import ABC, abstractmethod
from collections import deque

from src.api import Position, WorldAction, WorldActionType
MOVES = [
    (WorldActionType.MOVE_NORTH, -1, 0),
    (WorldActionType.MOVE_SOUTH, 1, 0),
    (WorldActionType.MOVE_WEST, 0, -1),
    (WorldActionType.MOVE_EAST, 0, 1),
]


def reconstruct_path(parent, target):
    path = [target]
    while parent[path[-1]] is not None:
        path.append(parent[path[-1]])
    path.reverse()
    return path


class PathFinder(ABC):

    def __init__(self, graph):
        self.graph = graph  
    @abstractmethod
    def can_enter(self, cell, enemies):
        pass

    def find_path(self, start, goal, enemies):
        parent = {start: None}  
        queue = deque()
        queue.append(start)

        while len(queue) > 0:
            cell = queue.popleft()
            if cell == goal:
                break
            for neighbor in self.graph.get(cell, []):
                if neighbor in parent:
                    continue
                if not self.can_enter(neighbor, enemies):
                    continue
                parent[neighbor] = cell
                queue.append(neighbor)

        if goal not in parent:
            return None
        return reconstruct_path(parent, goal)


class CarefulPathFinder(PathFinder):

    def can_enter(self, cell, enemies):
        return cell not in enemies


class BoldPathFinder(PathFinder):

    def can_enter(self, cell, enemies):
        return True


class AgentController:

    def __init__(self) -> None:
        self.level_key = None
        self.graph = None   
        self.careful = None
        self.bold = None
        self.exit_distance = None 

    def make_graph(self, state):
        terrain = state.level.terrain
        graph = {}
        for row in range(terrain.rows):
            for column in range(terrain.columns):
                cell = Position(row, column)
                if not state.is_traversable(cell):
                    continue
                neighbors = []
                for move, row_change, column_change in MOVES:
                    neighbor = Position(row + row_change, column + column_change)
                    if state.is_traversable(neighbor):
                        neighbors.append(neighbor)
                graph[cell] = neighbors

        self.graph = graph
        self.careful = CarefulPathFinder(graph)
        self.bold = BoldPathFinder(graph)
        self.exit_distance = self.distances_from(state.exit_position)

    def distances_from(self, goal):
        distance = {goal: 0}
        queue = deque()
        queue.append(goal)
        while len(queue) > 0:
            cell = queue.popleft()
            for neighbor in self.graph.get(cell, []):
                if neighbor not in distance:
                    distance[neighbor] = distance[cell] + 1
                    queue.append(neighbor)
        return distance

    def choose_action(self, state, agent_id: str) -> WorldAction:
        # A controller is normally fresh for each run, but rebuilding here also
        # keeps its cached graph correct if an instance is reused for a new map.
        level_key = (state.level_id, state.seed, state.terrain.terrain_rows)
        if self.level_key != level_key:
            self.make_graph(state)
            self.level_key = level_key

        here = state.agent_position
        exit_cell = state.exit_position

    
        direct = self.find_route(state, here, exit_cell)
        if direct is None:
            return WorldAction.wait()

        best = self.pick_reward(state, here, direct)

        if best is not None:
            reward, route = best
            if reward.position == here:
                return WorldAction(WorldActionType.COLLECT, target_id=reward.artifact_id)
        else:
            if here == exit_cell:
                return WorldAction(WorldActionType.EXIT)
            route = direct

        action = self.take_step(state, route[0])
        return self.keep_safe(state, action)


    def pick_reward(self, state, here, direct):
        if WorldActionType.COLLECT not in state.allowed_actions:
            return None

        limit = state.max_turns
        if state.deadline_turn is not None:
            limit = min(limit, state.deadline_turn)

        spent = self.cost_so_far(state)
        direct_cost = direct[1]
        lost_direct = self.points_lost(state, spent + direct_cost + 1)  
        best = None
        best_profit = -1
        for reward in state.level.artifacts:
            if reward.artifact_id in state.collected_artifact_ids:
                continue

            to_reward = self.find_route(state, here, reward.position)
            to_exit = self.find_route(state, reward.position, state.exit_position)
            if to_reward is None or to_exit is None:
                continue

            
            actions = to_reward[2] + 1 + to_exit[2] + 1
            if state.turn + actions > limit:
                continue

            total_cost = spent + to_reward[1] + 1 + to_exit[1] + 1 
            lost = self.points_lost(state, total_cost)
            profit = reward.value - (lost - lost_direct)

            if profit >= 0 and profit > best_profit:
                best = (reward, to_reward)
                best_profit = profit
        return best

    def cost_so_far(self, state):
        total = state.turn
        for enemy in state.level.enemies:
            if enemy.enemy_id in state.defeated_enemy_ids:
                total = total + enemy.encounter_penalty
        return total

    def points_lost(self, state, total_cost):
        extra = total_cost - state.baseline_cost
        if extra < 0:
            extra = 0
        return state.deduction_rate * extra


    def find_route(self, state, start, goal):
        enemies = self.enemies_on_map(state)

        finders = [self.careful]
        if len(enemies) > 0 and WorldActionType.ENGAGE in state.allowed_actions:
            finders.append(self.bold)

        best = None
        for finder in finders:
            path = finder.find_path(start, goal, enemies)
            if path is None:
                continue

            moves = len(path) - 1
            cost = moves
            actions = moves
            for cell in path[1:]:
                if cell in enemies:
                    cost = cost + 1 + enemies[cell].encounter_penalty  
                    actions = actions + 1                              
            if best is None or cost < best[1]:
                best = (path, cost, actions)
        return best

    def enemies_on_map(self, state):
        patrol_ids = []
        for patrol in state.level.patrols:
            patrol_ids.append(patrol.enemy_id)

        enemies = {}
        for enemy in state.level.enemies:
            if enemy.enemy_id in state.defeated_enemy_ids:
                continue
            if enemy.enemy_id in patrol_ids:
                continue
            enemies[enemy.position] = enemy
        return enemies


    def take_step(self, state, path):
        here = path[0]
        next_cell = path[1]

        enemies = self.enemies_on_map(state)
        if next_cell in enemies:
            return WorldAction(WorldActionType.ENGAGE, target_id=enemies[next_cell].enemy_id)

        for move, row_change, column_change in MOVES:
            if Position(here.row + row_change, here.column + column_change) == next_cell:
                return WorldAction(move)


    def patrol_cells(self, state):
        cells = set()
        for patrol in state.level.patrols:
            for seen in state.enemy_observations:
                if seen.enemy_id == patrol.enemy_id and seen.position is not None:
                    cells.add(seen.position)
                    if seen.phase is not None:
                        cells.add(patrol.positions[(seen.phase + 1) % patrol.period])
        return cells

    def cell_after(self, here, action):
        for move, row_change, column_change in MOVES:
            if action.action_type == move:
                return Position(here.row + row_change, here.column + column_change)
        return here

    def keep_safe(self, state, action):
        if action.action_type == WorldActionType.EXIT:
            return action
        danger = self.patrol_cells(state)
        here = state.agent_position
        if self.cell_after(here, action) not in danger:
            return action

        if here not in danger and WorldActionType.WAIT in state.allowed_actions:
            return WorldAction.wait()

        enemies = self.enemies_on_map(state)
        best_move = None
        best_distance = None
        for move, row_change, column_change in MOVES:
            cell = Position(here.row + row_change, here.column + column_change)
            if cell in danger or cell in enemies:
                continue
            if not state.is_traversable(cell):
                continue
            distance = self.exit_distance.get(cell)
            if distance is None:
                continue
            if best_distance is None or distance < best_distance:
                best_move = move
                best_distance = distance
        if best_move is None:
            return action
        return WorldAction(best_move)
