"""TODO: implement initial enemy data; introductory gameplay has no enemies."""
from src.api import EnemyDefinition, Position
 
 
class Enemy:
    def __init__(self, enemy_id: str, position: Position, encounter_penalty: int) -> None:
        self._data = EnemyDefinition(enemy_id, position, encounter_penalty)
 
    @property
    def enemy_id(self) -> str:
        return self._data.enemy_id
 
    @property
    def position(self) -> Position:
        return self._data.position
 
    @property
    def encounter_penalty(self) -> int:
        return self._data.encounter_penalty
 