import { useState, useEffect } from 'react';

interface UF {
    sigla: string;
    nome: string;
}

interface City {
    nome: string;
}

export function useIBGE(selectedUf?: string) {
    const [ufs, setUfs] = useState<UF[]>([]);
    const [citiesByUf, setCitiesByUf] = useState<{ uf: string; items: City[] }>({ uf: '', items: [] });

    useEffect(() => {
        fetch('https://servicodados.ibge.gov.br/api/v1/localidades/estados?orderBy=nome')
            .then(res => res.json())
            .then(data => setUfs(data))
            .catch(err => console.error("Erro ao buscar UFs:", err));
    }, []);

    useEffect(() => {
        if (!selectedUf) {
            return;
        }
        let cancelled = false;
        fetch(`https://servicodados.ibge.gov.br/api/v1/localidades/estados/${selectedUf}/municipios?orderBy=nome`)
            .then(res => res.json())
            .then((data: City[]) => {
                if (!cancelled) {
                    setCitiesByUf({ uf: selectedUf, items: data });
                }
            })
            .catch(err => console.error("Erro ao buscar Cidades:", err));

        return () => {
            cancelled = true;
        };
    }, [selectedUf]);

    const cities = selectedUf && citiesByUf.uf === selectedUf ? citiesByUf.items : [];

    return { ufs, cities };
}
