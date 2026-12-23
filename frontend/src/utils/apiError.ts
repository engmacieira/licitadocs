export interface ValidationErrorItem {
    loc: Array<string | number>;
    msg: string;
}

export interface ApiErrorResponseData {
    detail?: string | ValidationErrorItem[];
}

interface HttpErrorLike {
    code?: string;
    message?: string;
    response?: {
        status?: number;
        data?: ApiErrorResponseData;
    };
}

function asHttpErrorLike(error: unknown): HttpErrorLike | null {
    if (typeof error === 'object' && error !== null) {
        return error as HttpErrorLike;
    }
    return null;
}

/**
 * Extrai o campo bruto `detail` (string ou lista de erros de validação) de um erro HTTP/Axios.
 */
export function getApiErrorRawDetail(error: unknown): ApiErrorResponseData['detail'] {
    return asHttpErrorLike(error)?.response?.data?.detail;
}

/**
 * Extrai a mensagem `detail` de um erro HTTP/Axios/FastAPI, quando for string.
 */
export function getApiErrorDetail(error: unknown): string | undefined {
    const detail = getApiErrorRawDetail(error);
    return typeof detail === 'string' ? detail : undefined;
}

/**
 * Extrai o código de status HTTP de um erro HTTP/Axios.
 */
export function getApiErrorStatus(error: unknown): number | undefined {
    return asHttpErrorLike(error)?.response?.status;
}

/**
 * Extrai o código de erro (ex: `ECONNABORTED`) de um erro HTTP/Axios.
 */
export function getApiErrorCode(error: unknown): string | undefined {
    return asHttpErrorLike(error)?.code;
}
