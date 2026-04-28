<?php

use Illuminate\Support\Facades\Route;
use Modules\LetterBuilderApi\Http\Controllers\LetterBuilderApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('letterbuilderapis', LetterBuilderApiController::class)->names('letterbuilderapi');
});
