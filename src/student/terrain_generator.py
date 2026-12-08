"""TODO: generate canonical terrain deterministically from specification and seed."""
import random
from abc import ABC, abstractmethod

from src.api import GenerationFailure, Terrain, TerrainGenerationSpec, TerrainTopology

DIRECTIONS = [(-1, 0), (1, 0), (0, -1), (0, 1)]


class Shape(ABC):

    @abstractmethod
    def carve(self, grid, spec, rng):
        pass


class StraightPath(Shape):

    def carve(self, grid, spec, rng):
        shortest = max(spec.min_open_tiles, 2)  
        longest_across = min(spec.max_open_tiles, spec.columns)
        longest_down = min(spec.max_open_tiles, spec.rows)

        fits_across = shortest <= longest_across
        fits_down = shortest <= longest_down
        if not fits_across and not fits_down:
            raise GenerationFailure("TerrainGenerator", "no straight path fits")

        if fits_across and fits_down:
            across = rng.choice([True, False])
        else:
            across = fits_across

        if across:
            length = rng.randint(shortest, longest_across)
            row = rng.randrange(spec.rows)
            first = rng.randrange(spec.columns - length + 1)
            for i in range(length):
                grid[row][first + i] = "."
        else:
            length = rng.randint(shortest, longest_down)
            column = rng.randrange(spec.columns)
            first = rng.randrange(spec.rows - length + 1)
            for i in range(length):
                grid[first + i][column] = "."


class BentPath(Shape):

    def carve(self, grid, spec, rng):
        shapes = []
        for wide in range(2, spec.columns + 1):
            for tall in range(2, spec.rows + 1):
                if spec.min_open_tiles <= wide + tall - 1 <= spec.max_open_tiles:
                    shapes.append((wide, tall))
        if len(shapes) == 0:
            raise GenerationFailure("TerrainGenerator", "no bent path fits")

        wide, tall = rng.choice(shapes)
        top = rng.randrange(spec.rows - tall + 1)
        left = rng.randrange(spec.columns - wide + 1)

        corner_row = rng.choice([top, top + tall - 1])
        corner_column = rng.choice([left, left + wide - 1])

        for i in range(wide):
            grid[corner_row][left + i] = "."
        for i in range(tall):
            grid[top + i][corner_column] = "."


class GrowingShape(Shape):

    @abstractmethod
    def can_add(self, touching):
        pass

    def is_good(self, cells):
        return True

    def carve(self, grid, spec, rng):
        fewest = spec.min_open_tiles
        if fewest < 2 <= spec.max_open_tiles:
            fewest = 2

        for attempt in range(spec.max_attempts):
            wanted = rng.randint(fewest, spec.max_open_tiles)
            cells = self.grow(spec, rng, wanted)

            if len(cells) < fewest:
                continue  
            if not self.is_good(cells):
                continue  

            for row, column in cells:
                grid[row][column] = "."
            return

        raise GenerationFailure("TerrainGenerator", "could not grow the terrain")

    def grow(self, spec, rng, wanted):
        if wanted == 0:
            return []

        first = (rng.randrange(spec.rows), rng.randrange(spec.columns))
        cells = [first]
        floor = {first}

        while len(cells) < wanted:
            options = []
            for row in range(spec.rows):
                for column in range(spec.columns):
                    if (row, column) in floor:
                        continue
                    touching = self.count_touching(floor, row, column)
                    if self.can_add(touching):
                        options.append((row, column))
            if len(options) == 0:
                break  

            new_cell = rng.choice(options)
            cells.append(new_cell)
            floor.add(new_cell)
        return cells

    def count_touching(self, floor, row, column):
        count = 0
        for row_change, column_change in DIRECTIONS:
            if (row + row_change, column + column_change) in floor:
                count = count + 1
        return count


class BranchingTree(GrowingShape):

    def can_add(self, touching):
        return touching == 1 

    def is_good(self, cells):
        # A degree-three junction needs one centre tile and three neighbours.
        # Returning a smaller path would violate the BRANCHING_TREE topology.
        return len(cells) >= 4 and self.has_branch(cells)

    def has_branch(self, cells):
        floor = set(cells)
        for row, column in cells:
            if self.count_touching(floor, row, column) >= 3:
                return True
        return False


class GeneralArea(GrowingShape):
    def can_add(self, touching):
        return touching >= 1


class TerrainGenerator:
    def __init__(self) -> None:
        self._shapes = {
            TerrainTopology.STRAIGHT_PATH: StraightPath(),
            TerrainTopology.BENT_PATH: BentPath(),
            TerrainTopology.BRANCHING_TREE: BranchingTree(),
            TerrainTopology.GENERAL: GeneralArea(),
        }

    def generate_terrain(self, specification: TerrainGenerationSpec, seed: int) -> Terrain:
        rng = random.Random(seed)

        shape = self._shapes.get(specification.topology)
        if shape is None:
            raise GenerationFailure("TerrainGenerator", "unknown topology")

        grid = []
        for row in range(specification.rows):
            grid.append(["#"] * specification.columns)

        shape.carve(grid, specification, rng)  

        rows = []
        for line in grid:
            rows.append("".join(line))
        return Terrain(tuple(rows))
