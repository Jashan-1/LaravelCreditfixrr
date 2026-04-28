<?php

use Illuminate\Support\Facades\Route;
use Modules\LetterApi\Http\Controllers\LetterApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('letterapis', LetterApiController::class)->names('letterapi');
});
