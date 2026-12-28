import unittest
import sqlite3

from database import (
    init_db,
    insert_datajogo,
    insert_numero,
    insert_grupo,
    fetch_results,
    fetch_all_results_with_details,
)


class TestDatabase(unittest.TestCase):
    def setUp(self):
        # Cria um banco de dados em memória para cada teste
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        init_db(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_fluxo_insercao_e_consulta(self):
        """Testa inserir um resultado completo e recuperá-lo com JOIN."""
        data_id = insert_datajogo(self.conn, '03/01/2026', '14:00', 'PT')
        result_id = insert_numero(self.conn, data_id, '1234', '234', '34')
        insert_grupo(self.conn, data_id, result_id, '1º', 'avestruz')

        resultados = fetch_results(self.conn)
        self.assertEqual(len(resultados), 1)
        self.assertEqual(resultados[0]['numMilhar'], '1234')
        self.assertEqual(resultados[0]['numCentena'], '234')
        self.assertEqual(resultados[0]['numDezena'], '34')

        detalhes = fetch_all_results_with_details(self.conn)
        self.assertEqual(len(detalhes), 1)
        self.assertEqual(detalhes[0]['dt_jogo'], '03/01/2026')
        self.assertEqual(detalhes[0]['sigla_hora'], 'PT')
        self.assertEqual(detalhes[0]['animal'], 'avestruz')

    def test_multiplos_horarios_mesma_data(self):
        """Testa que a mesma data pode ter vários horários (PPT, PTM, ...)."""
        for sigla, horario in [('PPT', '09:30'), ('PTM', '11:30'), ('PT', '14:30')]:
            data_id = insert_datajogo(self.conn, '03/01/2026', horario, sigla)
            result_id = insert_numero(self.conn, data_id, '1000', '000', '00')
            insert_grupo(self.conn, data_id, result_id, '1º', 'touro')

        cur = self.conn.execute("SELECT COUNT(*) FROM datajogo")
        self.assertEqual(cur.fetchone()[0], 3)


if __name__ == '__main__':
    unittest.main()
